#!/usr/bin/env python3
"""Deploys, rolls back, backs up and restores the applications of one server. Needs only Python, Docker and restic.

Every application is described in apps/<name>:
  app.toml  subdomain, health check, databases and volumes to back up
  data.yml  databases and volumes: they live longer than any release
  app.yml   the release itself, in three profiles:
              setup  one-shot migrations
              web    runs in two colours, the new one starts next to the old one
              jobs   workers and bots: exactly one copy at a time
"""

import argparse
import contextlib
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

APPS = Path(os.environ.get("APPS_DIR", "/apps"))
SECRETS = Path(os.environ.get("SECRETS_DIR", "/secrets"))
STATE = Path(os.environ.get("STATE_DIR", "/state"))
SITES = Path(os.environ.get("SITES_DIR", "/sites"))
METRICS = Path(os.environ.get("METRICS_DIR", "/metrics"))
REGISTRY = os.environ.get("REGISTRY", "local")
DOMAIN = os.environ.get("DOMAIN", "localhost")
SCHEME = os.environ.get("SCHEME", "http")
PUBLIC_PORT = os.environ.get("PUBLIC_PORT", "")
KEEP_VERSIONS = 5
DRAIN_SECONDS = float(os.environ.get("DRAIN_SECONDS", "10"))
VERSION = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}")
NAME = re.compile(r"[a-z][a-z0-9-]{0,40}")


class Failure(Exception):
    """A clear message for the person, without a traceback."""


def say(message):
    print(f"{datetime.datetime.now():%H:%M:%S} {message}", flush=True)


def run(*command, env=None, check=True, quiet=False, stdin=None):
    result = subprocess.run(command, env={**os.environ, **(env or {})}, capture_output=True, text=True, input=stdin)
    if check and result.returncode:
        raise Failure(f"{' '.join(command[:6])}...: {(result.stderr or result.stdout).strip()[-1500:]}")
    if not quiet and result.stdout.strip():
        print(result.stdout.strip())
    return result


class App:
    def __init__(self, name):
        # The name comes from CI over SSH, so it must never become a path or an option.
        if not NAME.fullmatch(name) or not (APPS / name / "app.toml").is_file():
            raise Failure(f"Unknown application: {name!r}. Known: {', '.join(all_apps())}")
        self.name = name
        self.dir = APPS / name
        self.config = tomllib.loads((self.dir / "app.toml").read_text())
        self.port = self.config.get("upstream_port", 80)

    # --- state ---------------------------------------------------------------
    @property
    def state(self):
        path = STATE / f"{self.name}.json"
        return json.loads(path.read_text()) if path.exists() else {"color": None, "version": None, "history": []}

    def save(self, state):
        write(STATE / f"{self.name}.json", json.dumps(state, indent=2))

    # --- docker compose ------------------------------------------------------
    def compose(self, project, *args, version="none", color="none", file="app.yml", **options):
        secrets = SECRETS / f"{self.name}.env"
        command = ["docker", "compose", "-p", f"{self.name}-{project}", "-f", str(self.dir / file)]
        if secrets.is_file():
            command += ["--env-file", str(secrets)]
        port = f":{PUBLIC_PORT}" if PUBLIC_PORT else ""
        env = {
            "REGISTRY": REGISTRY,
            "VERSION": version,
            "UPSTREAM": self.upstream(color),
            "PUBLIC_URL": f"{SCHEME}://{self.config['subdomain']}.{DOMAIN}{port}",
            "SECURE_COOKIE": "true" if SCHEME == "https" else "false",
            "COMPOSE_PROFILES": "",
        }
        return run(*command, *args, env=env, **options)

    def data(self, *args, **options):
        return self.compose("data", *args, file="data.yml", **options)

    def start_data(self):
        for volume in [*self.config.get("volumes", []), *self.config.get("rebuilt_volumes", [])]:
            run("docker", "volume", "create", f"{self.name}-data_{volume}", quiet=True)
        self.data("up", "-d", "--wait", quiet=True)

    def upstream(self, color):
        return f"{self.name}-{color}"

    # --- proxy ---------------------------------------------------------------
    def route(self, color):
        """Sends new requests to this colour. Caddy reads the name from the file on every request.

        A reload would do as well, but it closes the connections that were accepted in the same millisecond.
        So Caddy is reloaded only when the description of the site changes, not on every release.
        """
        path = SITES / f"{self.name}.caddy"
        target = SITES / f"{self.name}.upstream"
        before = path.read_text() if path.exists() else None
        if not target.exists():
            write(target, self.upstream(color))
        if before != site(self):
            write(path, site(self))
            try:
                run("docker", "exec", "caddy", "caddy", "reload", "--config", "/etc/caddy/Caddyfile", quiet=True)
            except Failure:
                if before is None:
                    path.unlink()
                    target.unlink()
                else:
                    write(path, before)
                raise
        write(target, self.upstream(color))

    def wait_until_healthy(self, color, seconds=60):
        """Asks the new copy the way Caddy will ask it: over the network, not from inside the container."""
        url = f"http://{self.upstream(color)}:{self.port}{self.config['health']}"
        deadline = time.monotonic() + seconds
        good = 0
        problem = "no answer"
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(url, timeout=5) as response:
                    response.read()
                good += 1
                if good == 3:
                    return
            except (OSError, urllib.error.URLError) as error:
                good, problem = 0, error
            time.sleep(0.3)
        raise Failure(f"{url} is not healthy: {problem}")


def write(path, text):
    """Replaces a file at once, so that a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(text)
    temporary.chmod(0o644)
    temporary.replace(path)


def site(app):
    def block(subdomain, target, protected):
        lines = [f"{SCHEME}://{subdomain}.{DOMAIN} {{", "\timport common"]
        if protected:
            lines.append("\timport protected")
        return "\n".join([*lines, f"\treverse_proxy {target} {{", "\t\timport upstream", "\t}", "}"])

    blocks = [block(app.config["subdomain"], f"{{file./sites/{app.name}.upstream}}:{app.port}", False)]
    for extra in app.config.get("internal_sites", []):
        blocks.append(block(extra["subdomain"], extra["target"], True))
    return "\n".join(blocks) + "\n"


def all_apps():
    return sorted(path.parent.name for path in APPS.glob("*/app.toml"))


@contextlib.contextmanager
def lock():
    """One operation at a time: two pushes must not deploy together, a backup must not meet a migration."""
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / "lock", "w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            say("Another operation is running, waiting")
            fcntl.flock(file, fcntl.LOCK_EX)
        yield


# --- deploy ------------------------------------------------------------------


def deploy(app, version, rollback=False):
    if not VERSION.fullmatch(version):
        raise Failure(f"Wrong version: {version!r}")
    state = app.state
    old = state["color"]
    new = "green" if old == "blue" else "blue"
    started = time.monotonic()
    say(f"{app.name}: {state['version'] or 'nothing'} -> {version} ({new})")

    if REGISTRY != "local":
        app.compose(new, "--profile", "*", "pull", "--quiet", version=version, color=new)
    app.start_data()
    if not rollback:
        if old and app.config.get("databases"):
            import backup

            backup.save(app, tag="before-deploy")
        # Migrations run while the old version still works, so they must only add, not rename or drop.
        app.compose("jobs", "run", "--rm", "-T", "setup", version=version)

    try:
        app.compose(new, "--profile", "web", "up", "-d", "--wait", "--wait-timeout", "180", version=version, color=new, quiet=True)
        app.wait_until_healthy(new)
    except Failure as error:
        logs = app.compose(new, "--profile", "web", "logs", "--no-color", "--tail", "30", check=False, quiet=True).stdout
        app.compose(new, "--profile", "*", "down", check=False, quiet=True)
        raise Failure(f"{error}\n--- logs of {version} ---\n{logs}\nThe new version was removed. Visitors still use {state['version'] or 'nothing'}.") from None

    app.route(new)
    say(f"{app.name}: visitors are on {version}")
    # From here on the state is true even if the next steps fail.
    history = [item for item in state["history"] if item["version"] != version]
    if state["version"] and state["version"] != version:
        history = [{"version": state["version"], "at": state.get("at")}, *(item for item in history if item["version"] != state["version"])]
    app.save({"color": new, "version": version, "at": now(), "rolled_back": rollback, "history": history[:KEEP_VERSIONS]})
    write_deploy_metrics()

    # Old jobs stop before new ones start: two copies of a bot would answer twice.
    if jobs(app, version):
        app.compose("jobs", "--profile", "jobs", "up", "-d", "--wait", "--wait-timeout", "180", version=version, quiet=True)
    if old:
        time.sleep(DRAIN_SECONDS)
        app.compose(old, "--profile", "web", "down", "--timeout", "30", quiet=True)
    remove_old_images(app)
    say(f"{app.name}: done in {time.monotonic() - started:.0f} s")


def jobs(app, version):
    listed = app.compose("jobs", "--profile", "jobs", "config", "--services", version=version, quiet=True).stdout
    return listed.split()


def roll_back(app, version=None):
    history = app.state["history"]
    if version is None:
        if not history:
            raise Failure(f"{app.name} has no previous version")
        version = history[0]["version"]
    elif version not in [item["version"] for item in history]:
        raise Failure(f"{version} was not deployed here. Known: {', '.join(item['version'] for item in history)}")
    deploy(app, version, rollback=True)


def remove_old_images(app):
    """Keeps the images that a rollback may need."""
    if REGISTRY == "local":
        return
    keep = {app.state["version"], *(item["version"] for item in app.state["history"])}
    images = app.compose("none", "--profile", "*", "config", "--images", version="VERSION", quiet=True).stdout.split()
    for repository in {image.rsplit(":", 1)[0] for image in images if image.endswith(":VERSION")}:
        tags = run("docker", "images", "--format", "{{.Tag}}", repository, quiet=True).stdout.split()
        for tag in set(tags) - keep - {"<none>"}:
            run("docker", "rmi", f"{repository}:{tag}", check=False, quiet=True)


def now():
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def write_deploy_metrics():
    lines = ["# TYPE app_deployed_timestamp_seconds gauge"]
    for name in all_apps():
        state = App(name).state
        if state["version"]:
            at = datetime.datetime.fromisoformat(state["at"]).timestamp()
            lines.append(f'app_deployed_timestamp_seconds{{app="{name}",version="{state["version"]}",color="{state["color"]}"}} {at:.0f}')
    # The list of sites for monitoring: the same address and path that visitors use.
    sites = []
    lines.append("# TYPE site_info gauge")
    for name in all_apps():
        app = App(name)
        if app.state["version"]:
            host = f"{app.config['subdomain']}.{DOMAIN}"
            lines.append(f'site_info{{app="{name}",host="{host}"}} 1')
            sites.append({"targets": [f"{SCHEME}://{host}{app.config['health']}"], "labels": {"app": name}})
    write(METRICS / "sites.json", json.dumps(sites, indent=2))
    write(METRICS / "deploys.prom", "\n".join(lines) + "\n")


def status():
    print(f"{'application':<24}{'version':<20}{'colour':<8}{'deployed':<28}previous")
    for name in all_apps():
        state = App(name).state
        previous = state["history"][0]["version"] if state["history"] else "-"
        print(f"{name:<24}{state['version'] or '-':<20}{state['color'] or '-':<8}{state.get('at') or '-':<28}{previous}")


def main(arguments=None):
    parser = argparse.ArgumentParser(prog="ops", description="Applications of this server")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="what is running")
    item = commands.add_parser("deploy", help="start a version without downtime")
    item.add_argument("app")
    item.add_argument("version")
    item = commands.add_parser("rollback", help="return the previous version")
    item.add_argument("app")
    item.add_argument("version", nargs="?")
    item = commands.add_parser("backup", help="save databases and files, then prove that they can be restored")
    item.add_argument("app", nargs="?")
    item = commands.add_parser("snapshots", help="list of backups")
    item.add_argument("app")
    item = commands.add_parser("restore", help="REPLACES the data of an application with a backup")
    item.add_argument("app")
    item.add_argument("snapshot")
    item.add_argument("--yes", action="store_true", help="do not ask")
    item.add_argument("--broken", action="store_true", help="the present data are damaged, do not try to save them first")
    options = parser.parse_args(arguments)

    import backup

    if options.command == "status":
        return status()
    if options.command == "snapshots":
        return backup.snapshots(App(options.app))
    with lock():
        if options.command == "deploy":
            deploy(App(options.app), options.version)
        elif options.command == "rollback":
            roll_back(App(options.app), options.version)
        elif options.command == "backup":
            backup.backup([App(options.app)] if options.app else [App(name) for name in all_apps()])
        elif options.command == "restore":
            backup.restore(App(options.app), options.snapshot, options.yes, options.broken)


if __name__ == "__main__":
    if (SECRETS / "docker" / "config.json").is_file():
        os.environ["DOCKER_CONFIG"] = str(SECRETS / "docker")
    # "import ops" in backup.py must find this module and not load it again.
    sys.modules["ops"] = sys.modules["__main__"]
    try:
        main()
    except Failure as error:
        sys.exit(f"FAILED: {error}")
