import json
import tomllib
from pathlib import Path

import backup
import containers
import gate
import pytest

import ops

APPS = Path(__file__).parents[2] / "apps"


@pytest.fixture
def server(monkeypatch, tmp_path):
    """A server without Docker: every command is written down, chosen ones fail."""
    calls, broken = [], []
    for name in ("STATE", "SITES", "METRICS", "SECRETS"):
        (tmp_path / name).mkdir()
        for module in (ops, backup):
            monkeypatch.setattr(module, name, tmp_path / name, raising=False)
    monkeypatch.setattr(ops, "APPS", APPS)
    monkeypatch.setattr(ops, "DRAIN_SECONDS", 0)
    monkeypatch.setattr(backup, "save", lambda app, tag: calls.append(f"backup {tag}"))

    def run(*command, env=None, check=True, **_):
        line = " ".join(command)
        project = command[command.index("-p") + 1] if "-p" in command else ""
        words = f"{project} {(env or {}).get('VERSION', '')} {' '.join(command[command.index('-f') + 2 :] if '-f' in command else command)}".strip()
        calls.append(words)
        if check and any(text in words for text in broken):
            raise ops.Failure(line)
        return type("Result", (), {"stdout": "job" if "--services" in command else "", "stderr": "", "returncode": 0})

    monkeypatch.setattr(ops, "run", run)

    def healthy(app, color, seconds=60):
        if "health" in broken:
            raise ops.Failure("not healthy")

    monkeypatch.setattr(ops.App, "wait_until_healthy", healthy)
    return type("Server", (), {"calls": calls, "broken": broken, "path": tmp_path})


def position(calls, text):
    return next(index for index, call in enumerate(calls) if text in call)


def test_the_order_of_a_release(server):
    app = ops.App("demo")
    ops.deploy(app, "1")
    server.calls.clear()
    ops.deploy(app, "2")
    steps = [
        "backup before-deploy",
        "demo-jobs 2 run --rm -T setup",
        "demo-green 2 --profile web up",
        "demo-jobs 2 --profile jobs up",
        "demo-blue none --profile web down",
    ]
    places = [position(server.calls, step) for step in steps]
    assert places == sorted(places)
    assert (server.path / "SITES/demo.upstream").read_text() == "demo-green"
    # A reload can drop a connection, so a usual release does not need it.
    assert not any("reload" in call for call in server.calls)
    assert app.state["version"] == "2" and app.state["history"][0]["version"] == "1"
    assert 'version="2"' in (server.path / "METRICS/deploys.prom").read_text()


@pytest.mark.parametrize("problem", ["demo-green 2 --profile web up", "health", "setup"])
def test_a_bad_release_changes_nothing_for_visitors(server, problem):
    app = ops.App("demo")
    ops.deploy(app, "1")
    server.calls.clear()
    server.broken.append(problem)
    with pytest.raises(ops.Failure):
        ops.deploy(app, "2")
    assert app.state["version"] == "1"
    assert (server.path / "SITES/demo.upstream").read_text() == "demo-blue"
    assert not any("demo-blue" in call and "down" in call for call in server.calls)
    # The next good release still works.
    server.broken.clear()
    ops.deploy(app, "3")
    assert app.state["version"] == "3"


def test_a_site_that_caddy_does_not_accept_leaves_no_traces(server):
    server.broken.append("caddy reload")
    with pytest.raises(ops.Failure):
        ops.deploy(ops.App("demo"), "1")
    assert list((server.path / "SITES").iterdir()) == []


def test_rollback_goes_back_and_forth_without_migrations(server):
    app = ops.App("demo")
    for version in ("1", "2", "3"):
        ops.deploy(app, version)
    server.calls.clear()
    ops.roll_back(app)
    assert app.state["version"] == "2" and not any("setup" in call and "run" in call for call in server.calls)
    ops.roll_back(app)
    assert app.state["version"] == "3"
    ops.roll_back(app, "1")
    assert app.state["version"] == "1"
    with pytest.raises(ops.Failure, match="was not deployed here"):
        ops.roll_back(app, "9")


@pytest.mark.parametrize("name", ["../demo", "demo;ls", "-p", "", "unknown", "Demo"])
def test_strange_names_are_rejected(server, name):
    with pytest.raises(ops.Failure):
        ops.App(name)


@pytest.mark.parametrize("version", ["-1", "a b", "$(id)", "", "x" * 101, "1\n2", "../1"])
def test_strange_versions_are_rejected(server, version):
    with pytest.raises(ops.Failure):
        ops.deploy(ops.App("demo"), version)


@pytest.mark.parametrize(
    ("command", "allowed"),
    [
        ("deploy support-agent 3f2a1bc", ["deploy", "support-agent", "3f2a1bc"]),
        ("rollback support-agent", ["rollback", "support-agent"]),
        ("status", ["status"]),
        ("restore support-agent latest --yes", None),
        ("backup", None),
        ("deploy support-agent 1; rm -rf /", None),
        ("deploy support-agent $(id)", None),
        ("deploy --help 1", None),
        ("bash", None),
        ("", None),
        (None, None),
    ],
)
def test_the_key_of_ci_can_only_deploy(command, allowed):
    assert gate.parse(command) == allowed


def test_a_failed_backup_is_loud_and_does_not_stop_others(server, monkeypatch):
    ops.deploy(ops.App("demo"), "1")
    monkeypatch.setattr(backup, "save", lambda app, tag="daily": (_ for _ in ()).throw(ops.Failure("disk")))
    with pytest.raises(ops.Failure, match="No backup of: demo"):
        backup.backup([ops.App("demo")])
    text = (server.path / "METRICS/backups.prom").read_text()
    assert 'backup_last_ok{app="demo"} 0' in text and 'backup_last_success_timestamp_seconds{app="demo"} 0' in text


def test_every_application_is_described_completely():
    names = [path.parent for path in APPS.glob("*/app.toml")]
    subdomains = set()
    for folder in names:
        config = tomllib.loads((folder / "app.toml").read_text())
        assert config["health"].startswith("/") and config["subdomain"] not in subdomains
        subdomains.add(config["subdomain"])
        assert "profiles: [setup]" in (folder / "app.yml").read_text() and "${UPSTREAM}" in (folder / "app.yml").read_text()
        data = (folder / "data.yml").read_text()
        for database in config.get("databases", []):
            assert f"  {database['service']}:" in data


def test_container_labels():
    def of(project, **more):
        return containers.labels({"Names": ["/x"], "Labels": {"com.docker.compose.project": project, "com.docker.compose.service": "web", **more}})

    assert (of("support-agent-green")["app"], of("support-agent-green")["part"]) == ("support-agent", "green")
    assert of("platform")["app"] == "platform" and of("somebody-else") is None
    assert of("platform", **{"com.docker.compose.oneoff": "True"}) is None


def test_the_state_survives_a_restart(server):
    ops.deploy(ops.App("demo"), "1")
    assert json.loads((server.path / "STATE/demo.json").read_text())["color"] == "blue"
