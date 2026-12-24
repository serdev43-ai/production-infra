#!/usr/bin/env python3
"""Proof on the local stand: visitors keep coming while versions are deployed, broken and rolled back. Needs only Python and Docker."""

import collections
import http.client
import json
import os
import subprocess
import sys
import threading
import time

PORT = int(os.environ.get("STAND_PORT") or 8100)
answers = collections.Counter()
failures = []
slowest = 0.0
running = True


def visitor(path):
    global slowest
    while running:
        started = time.monotonic()
        try:
            connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
            connection.request("GET", path, headers={"Host": "demo.localhost"})
            response = connection.getresponse()
            body = response.read()
            if response.status != 200:
                failures.append(f"{path}: {response.status}")
            elif path == "/api/orders":
                answers[json.loads(body)["version"]] += 1
            else:
                answers["slow requests"] += 1
            connection.close()
        except (OSError, http.client.HTTPException) as error:
            failures.append(f"{path}: {error!r}")
        if path != "/slow":
            slowest = max(slowest, time.monotonic() - started)
        time.sleep(0.02)


def ops(*command, expect=0):
    result = subprocess.run(["docker", "compose", "run", "--rm", "-T", "ops", *command], capture_output=True, text=True)
    if (result.returncode != 0) != (expect != 0):
        sys.exit(f"FAIL: ops {' '.join(command)}: exit code {result.returncode}\n{result.stdout}{result.stderr}")
    return result.stdout + result.stderr


def version():
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    connection.request("GET", "/api/orders", headers={"Host": "demo.localhost"})
    return json.loads(connection.getresponse().read())["version"]


def check(condition, message):
    if not condition:
        sys.exit(f"FAIL: {message}")
    print(f"OK: {message}", flush=True)


def main():
    global running
    threads = [threading.Thread(target=visitor, args=(path,), daemon=True) for path in ["/api/orders"] * 6 + ["/slow"] * 2]
    for thread in threads:
        thread.start()
    before = version()
    other = "1" if before == "2" else "2"

    started = time.monotonic()
    ops("deploy", "demo", other)
    check(version() == other, f"version {before} -> {other} in {time.monotonic() - started:.0f} s")

    output = ops("deploy", "demo", "3-broken", expect=1)
    check(version() == other and "Visitors still use" in output, "a broken version never reaches visitors")

    started = time.monotonic()
    ops("rollback", "demo")
    check(version() == before, f"rollback to {before} in {time.monotonic() - started:.0f} s")

    running = False
    for thread in threads:
        thread.join(20)
    total = sum(answers.values())
    check(not failures, f"{total} requests, failed: {len(failures)} {failures[:3] or ''}")
    print(f"    {dict(answers)}, slowest answer {slowest:.2f} s")


if __name__ == "__main__":
    main()
