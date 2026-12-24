#!/usr/bin/env python3
"""Fire drill on the local stand: the demo application starts to fail, an alert and an explanation must arrive. Takes about two minutes."""

import http.client
import os
import subprocess
import sys
import time

PORT = int(os.environ.get("STAND_PORT") or 8100)


def get(host, path="/"):
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    connection.request("GET", path, headers={"Host": host})
    response = connection.getresponse()
    return response.status, response.read().decode()


def switch():
    names = subprocess.run(["docker", "ps", "--format", "{{.Names}}", "--filter", "name=^demo-(blue|green)-web-1$"], capture_output=True, text=True, check=True)
    subprocess.run(["docker", "kill", "--signal", "USR1", names.stdout.split()[0]], check=True, stdout=subprocess.DEVNULL)


already = get("telegram.localhost")[1].count("🔎 <b>demo</b>")
switch()
started = time.monotonic()
try:
    if get("demo.localhost", "/api/orders")[0] != 500:
        sys.exit("FAIL: the application does not fail")
    print("OK: the application answers with errors", flush=True)
    while time.monotonic() - started < 240:
        for _ in range(10):
            get("demo.localhost", "/api/orders")
            time.sleep(0.2)
        messages = get("telegram.localhost")[1]
        if messages.count("🔎 <b>demo</b>") > already:
            break
    else:
        sys.exit("FAIL: no explanation arrived")
finally:
    switch()
explanation = messages.rsplit("🔎 <b>demo</b>", 1)[1]
if "too many clients" not in explanation:
    sys.exit(f"FAIL: the explanation does not name the cause: {explanation}")
print(f"OK: the alert and the explanation with the right cause arrived in {time.monotonic() - started:.0f} s")
