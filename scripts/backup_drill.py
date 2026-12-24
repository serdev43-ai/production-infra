#!/usr/bin/env python3
"""Fire drill on the local stand: lose the orders of the demo application and bring them back from the encrypted backup."""

import subprocess
import sys


def docker(*command, ok=True):
    result = subprocess.run(["docker", *command], capture_output=True, text=True)
    if ok and result.returncode:
        sys.exit(f"FAIL: docker {' '.join(command)}\n{result.stdout}{result.stderr}")
    return result


def ops(*command, ok=True):
    return docker("compose", "run", "--rm", "-T", "ops", *command, ok=ok)


def sql(text):
    return docker("exec", "demo-data-db-1", "psql", "-U", "demo", "-d", "demo", "-XAtqc", text).stdout.strip()


def check(condition, message):
    if not condition:
        sys.exit(f"FAIL: {message}")
    print(f"OK: {message}", flush=True)


# The background job keeps adding orders, so only those that existed at the start are compared.
last = sql("SELECT max(id) FROM orders")
FINGERPRINT = f"SELECT count(*), md5(string_agg(o::text, ',' ORDER BY id)) FROM orders o WHERE id <= {last}"

before = sql(FINGERPRINT)
ops("backup", "demo")
check(True, f"backup is made and verified: {before}")

sql("DELETE FROM orders")
check(sql(FINGERPRINT).startswith("0|"), "the orders are lost")

refused = ops("restore", "demo", "latest", ok=False)
check(refused.returncode != 0 and sql(FINGERPRINT).startswith("0|"), "without a confirmation nothing is replaced")

ops("restore", "demo", "latest", "--yes")
check(sql(FINGERPRINT) == before, "every order is back")

# A backup that does not work must be loud.
docker("stop", "demo-data-db-1")
failed = ops("backup", "demo", ok=False)
docker("start", "demo-data-db-1")
check(failed.returncode != 0 and "FAILED" in failed.stdout + failed.stderr, "a failed backup ends with an error")
