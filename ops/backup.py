"""Backups with proof: every dump is restored into a temporary database and compared with the original."""

import contextlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ops import METRICS, STATE, App, Failure, all_apps, now, run, say, write

KEEP = ["--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "6"]


def container(app, service):
    found = app.data("ps", "-q", service, quiet=True).stdout.strip()
    if not found:
        raise Failure(f"{app.name}: {service} is not running")
    return found


COUNT = """SELECT format('SELECT %L, count(*) FROM %I.%I;', schemaname || '.' || relname, schemaname, relname)
FROM pg_stat_user_tables ORDER BY 1"""


def count_rows(database, user, name, snapshot=None):
    """Exact number of rows in every table."""

    def psql(sql):
        return run("docker", "exec", "-i", database, "psql", "-U", user, "-d", name, "-XAtq", "-v", "ON_ERROR_STOP=1", stdin=sql, quiet=True).stdout

    begin = f"BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\nSET TRANSACTION SNAPSHOT '{snapshot}';\n" if snapshot else "BEGIN;\n"
    counted = psql(f"{begin}{COUNT} \\gexec\nCOMMIT;")
    return {table: int(count) for table, count in (line.rsplit("|", 1) for line in counted.splitlines())}


@contextlib.contextmanager
def frozen(database, user, name):
    """Holds one moment of a working database: the dump and the count of rows see the same data."""
    session = subprocess.Popen(["docker", "exec", "-i", database, "psql", "-U", user, "-d", name, "-XAtq"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        session.stdin.write("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\nSELECT pg_export_snapshot();\n")
        session.stdin.flush()
        snapshot = session.stdout.readline().strip()
        if not snapshot:
            raise Failure(f"{name}: the database does not answer")
        yield snapshot
    finally:
        session.stdin.close()
        session.wait(timeout=10)


def dump(database, user, name, path):
    with frozen(database, user, name) as snapshot:
        rows = count_rows(database, user, name, snapshot)
        with open(path, "wb") as file:
            command = ["docker", "exec", database, "pg_dump", "-U", user, "-d", name, "-Fc", "--no-owner", f"--snapshot={snapshot}"]
            result = subprocess.run(command, stdout=file, stderr=subprocess.PIPE, text=False)
        if result.returncode:
            raise Failure(f"pg_dump {name}: {result.stderr.decode()[-800:]}")
    return rows


def load(database, user, name, path):
    with open(path, "rb") as file:
        command = ["docker", "exec", "-i", database, "pg_restore", "-U", user, "-d", name, "--no-owner", "--exit-on-error", "--single-transaction"]
        result = subprocess.run(command, stdin=file, capture_output=True)
    if result.returncode:
        raise Failure(f"pg_restore {name}: {result.stderr.decode()[-800:]}")


def verify(image, path, expected):
    """Starts an empty database of the same image without a network, restores the dump and compares every table."""
    name = f"restore-test-{secrets.token_hex(4)}"
    run("docker", "run", "-d", "--rm", "--name", name, "--network", "none", "--memory", "512m", "--tmpfs", "/var/lib/postgresql/data",
        "-e", "POSTGRES_HOST_AUTH_METHOD=trust", image, quiet=True)  # fmt: skip
    try:
        for _ in range(120):
            # -h: during the first start the server answers only on the local socket.
            if run("docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres", check=False, quiet=True).returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise Failure("The temporary database did not start")
        load(name, "postgres", "postgres", path)
        restored = count_rows(name, "postgres", "postgres")
    finally:
        run("docker", "rm", "-f", name, check=False, quiet=True)
    if restored != expected:
        different = [table for table in {*restored, *expected} if restored.get(table) != expected.get(table)]
        raise Failure(f"The restored copy differs in: {', '.join(sorted(different))}")
    return sum(restored.values())


def restic(*arguments, **options):
    if not os.environ.get("RESTIC_PASSWORD"):
        raise Failure("RESTIC_PASSWORD is empty: backups are never stored without encryption")
    return run("restic", "--quiet", *arguments, **options)


def prepare_repository():
    if restic("cat", "config", check=False, quiet=True).returncode:
        restic("init", quiet=True)
        say("A new storage for backups was created")


def copy_volume(volume, target):
    """Files of a volume as a tar, read through a container without a network."""
    with open(target, "wb") as file:
        command = ["docker", "run", "--rm", "--network", "none", "-v", f"{volume}:/data:ro", "busybox:1.37", "tar", "-C", "/data", "-cf", "-", "."]
        result = subprocess.run(command, stdout=file, stderr=subprocess.PIPE)
    if result.returncode:
        raise Failure(f"{volume}: {result.stderr.decode()[-500:]}")


def save(app, tag="daily"):
    """Dump, encrypted upload, download, restore, comparison. Returns the number of rows."""
    with tempfile.TemporaryDirectory(prefix="backup-") as temporary:
        folder = Path(temporary) / app.name
        folder.mkdir()
        expected = {}
        images = {}
        for database in app.config.get("databases", []):
            source = container(app, database["service"])
            image = run("docker", "inspect", "--format", "{{.Config.Image}}", source, quiet=True).stdout.strip()
            for name in database["names"]:
                expected[name] = dump(source, database["user"], name, folder / f"{name}.dump")
                images[name] = image
        for volume in app.config.get("volumes", []):
            copy_volume(f"{app.name}-data_{volume}", folder / f"{volume}.tar")
        write(folder / "manifest.json", json.dumps({"app": app.name, "version": app.state["version"], "at": now(), "rows": expected}, indent=2))

        prepare_repository()
        restic("backup", "--host", app.name, "--tag", tag, str(folder), quiet=True)
        size = sum(file.stat().st_size for file in folder.iterdir())
        shutil.rmtree(folder)

        # The check uses the copy from the storage, not the file that was just written here.
        back = Path(temporary) / "back"
        restic("restore", "latest", "--host", app.name, "--target", str(back), quiet=True)
        found = next(back.rglob("manifest.json")).parent
        rows = sum(verify(images[name], found / f"{name}.dump", expected[name]) for name in expected)
        for volume in app.config.get("volumes", []):
            run("tar", "-tf", str(found / f"{volume}.tar"), quiet=True)
    say(f"{app.name}: backup is restored and compared, {rows} rows, {size / 1e6:.1f} MB")
    return rows, size


def backup(apps):
    failed = []
    results = json.loads(path.read_text()) if (path := STATE / "backups.json").exists() else {}
    for app in apps:
        if not app.state["version"] or not (app.config.get("databases") or app.config.get("volumes")):
            continue
        started = time.monotonic()
        try:
            rows, size = save(app)
            results[app.name] = {"success": time.time(), "rows": rows, "size": size, "seconds": round(time.monotonic() - started, 1), "ok": 1}
        except (Failure, OSError, subprocess.SubprocessError) as error:
            # One broken application must not leave the others without a backup.
            print(f"FAILED: backup of {app.name}: {error}", file=sys.stderr, flush=True)
            results[app.name] = {**results.get(app.name, {"success": 0, "rows": 0, "size": 0, "seconds": 0}), "ok": 0}
            failed.append(app.name)
    # An application that was removed from the server must not raise alarms about old backups.
    results = {name: result for name, result in results.items() if name in all_apps() and App(name).state["version"]}
    write(STATE / "backups.json", json.dumps(results))
    write_metrics(results)
    if len(apps) == len(all_apps()) and not failed:
        restic("forget", "--group-by", "host,tags", *KEEP, "--prune", quiet=True)
    if failed:
        raise Failure(f"No backup of: {', '.join(failed)}")


def write_metrics(results):
    names = {"success": "backup_last_success_timestamp_seconds", "ok": "backup_last_ok", "rows": "backup_rows", "size": "backup_size_bytes", "seconds": "backup_duration_seconds"}
    lines = []
    for key, metric in names.items():
        lines.append(f"# TYPE {metric} gauge")
        lines += [f'{metric}{{app="{app}"}} {result[key]:.0f}' for app, result in results.items()]
    write(METRICS / "backups.prom", "\n".join(lines) + "\n")


def snapshots(app):
    listed = json.loads(restic("snapshots", "--host", app.name, "--json", quiet=True).stdout or "[]")
    for item in listed:
        print(f"{item['short_id']}  {item['time'][:19]}  {', '.join(item.get('tags') or [])}")


def restore(app, snapshot, confirmed=False, broken=False):
    with tempfile.TemporaryDirectory(prefix="restore-") as temporary:
        restic("restore", snapshot, "--host", app.name, "--target", temporary, quiet=True)
        manifest = next(Path(temporary).rglob("manifest.json"), None)
        if not manifest or json.loads(manifest.read_text())["app"] != app.name:
            raise Failure(f"{snapshot} is not a backup of {app.name}")
        info = json.loads(manifest.read_text())
        say(f"Backup of {app.name} {info['version']} from {info['at']}: {sum(sum(rows.values()) for rows in info['rows'].values())} rows")
        if not confirmed:
            if not sys.stdin.isatty() or input(f"Everything newer will be lost. Type {app.name} to continue: ") != app.name:
                raise Failure("Nothing was changed")
        app.start_data()
        state = app.state
        if state["version"]:
            if not broken:
                try:
                    save(app, tag="before-restore")
                except Failure as error:
                    raise Failure(f"The present data cannot be saved: {error}\nNothing was changed. If they are lost anyway, add --broken.") from None
            app.compose("jobs", "--profile", "jobs", "stop", version=state["version"], quiet=True)
            app.compose(state["color"], "--profile", "web", "stop", version=state["version"], color=state["color"], quiet=True)
        try:
            for database in app.config.get("databases", []):
                source = container(app, database["service"])
                for name in database["names"]:
                    replace(source, database["user"], name, manifest.parent / f"{name}.dump", info["rows"][name])
            for volume in app.config.get("volumes", []):
                with open(manifest.parent / f"{volume}.tar", "rb") as file:
                    command = ["docker", "run", "--rm", "-i", "--network", "none", "-v", f"{app.name}-data_{volume}:/data", "busybox:1.37",
                               "sh", "-c", "find /data -mindepth 1 -delete && tar -C /data -xf -"]  # fmt: skip
                    if subprocess.run(command, stdin=file).returncode:
                        raise Failure(f"{volume}: files were not restored")
        finally:
            if state["version"]:
                app.compose(state["color"], "--profile", "web", "up", "-d", "--wait", version=state["version"], color=state["color"], quiet=True)
                app.compose("jobs", "--profile", "jobs", "up", "-d", version=state["version"], quiet=True)
    say(f"{app.name}: restored")


def replace(source, user, name, path, expected):
    """Restores next to the working database and swaps the names, so a bad dump cannot destroy anything."""
    fresh, old = f"{name}_restored", f"{name}_replaced"

    def sql(*statements):
        run("docker", "exec", source, "psql", "-U", user, "-d", "postgres", "-Xq", "-v", "ON_ERROR_STOP=1", *(part for text in statements for part in ("-c", text)), quiet=True)

    sql(f'DROP DATABASE IF EXISTS "{fresh}" WITH (FORCE)', f'CREATE DATABASE "{fresh}"')
    load(source, user, fresh, path)
    if count_rows(source, user, fresh) != expected:
        raise Failure(f"{name}: the restored copy differs, the working database was not touched")
    sql(
        f'DROP DATABASE IF EXISTS "{old}" WITH (FORCE)',
        f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{name}'",
        f'ALTER DATABASE "{name}" RENAME TO "{old}"',
        f'ALTER DATABASE "{fresh}" RENAME TO "{name}"',
        f'DROP DATABASE "{old}" WITH (FORCE)',
    )


__all__ = ["App", "backup", "restore", "save", "snapshots"]
