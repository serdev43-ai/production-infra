#!/usr/bin/env python3
"""Records a real run of the local stand for the page in demo-page. The stand must be running.

python3 scripts/record_demo.py release|incident|backup <file>
"""

import collections
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time

PORT = int(os.environ.get("STAND_PORT") or 8100)
STEP = 0.5
start = time.monotonic()
events = []
traffic = collections.defaultdict(collections.Counter)
running = True


def now():
    return round(time.monotonic() - start, 1)


def note(kind, text):
    print(f"{now():6.1f} {kind}: {text}", flush=True)
    events.append({"at": now(), "kind": kind, "text": text})


def get(host, path):
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
    try:
        connection.request("GET", path, headers={"Host": host})
        response = connection.getresponse()
        return response.status, response.read().decode()
    finally:
        connection.close()


def visitor(path, pause):
    while running:
        try:
            status, body = get("demo.localhost", path)
            answer = "failed" if status != 200 else "slow" if path == "/slow" else json.loads(body)["version"]
        except OSError, http.client.HTTPException:
            answer = "failed"
        traffic[int(now() / STEP)][answer] += 1
        time.sleep(pause)


def visitors(paths, pause=0.02):
    for path in paths:
        threading.Thread(target=visitor, args=(path, pause), daemon=True).start()


def run(command, shown):
    """The time of every line is the time when it appeared."""
    note("command", shown)
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in process.stdout:
        # Clock in the output is replaced by the time of the recording. Messages of docker compose itself are not interesting.
        line = re.sub(r"^\d\d:\d\d:\d\d ", "", line.rstrip())
        if line and not re.match(r"\s*(Container|Network|Volume) ", line):
            note("output", line)
    note("exit", str(process.wait()))


def ops(*command):
    run(["docker", "compose", "--progress", "quiet", "run", "--rm", "-T", "ops", *command], f"ops {' '.join(command)}")


def release():
    visitors(["/api/orders"] * 6 + ["/slow"] * 2)
    time.sleep(3)
    for command in (["deploy", "demo", "2"], ["deploy", "demo", "3-broken"], ["rollback", "demo"]):
        ops(*command)
        time.sleep(2.5)


def incident():
    def messages():
        # Alerts about the stand itself, for example without Grafana to save memory, are not a part of the drill.
        return [text for text in re.findall(r'<div class="m">(.*?)<time>', get("telegram.localhost", "/")[1], re.S) if "<b>demo</b>" in text]

    def switch():
        names = subprocess.run(["docker", "ps", "--format", "{{.Names}}", "--filter", "name=^demo-(blue|green)-web-1$"], capture_output=True, text=True, check=True)
        subprocess.run(["docker", "kill", "--signal", "USR1", names.stdout.split()[0]], check=True, stdout=subprocess.DEVNULL)

    seen = len(messages())
    visitors(["/api/orders"], 0.2)
    time.sleep(3)
    switch()
    note("break", "the application answers with errors")
    try:
        while now() < 240 and not any("🔎" in event["text"] for event in events):
            time.sleep(0.5)
            try:
                fresh = messages()[seen:]
            except OSError:
                # A busy laptop: the message is still there on the next try.
                continue
            for text in fresh:
                note("telegram", text)
                seen += 1
    finally:
        switch()
        note("repair", "the application works again")
    time.sleep(3)


def backup():
    def sql(text):
        command = ["docker", "exec", "demo-data-db-1", "psql", "-U", "demo", "-d", "demo", "-XAtqc", text]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()

    last = sql("SELECT max(id) FROM orders")
    count = f"SELECT count(*), md5(string_agg(o::text, ',' ORDER BY id)) FROM orders o WHERE id <= {last}"
    note("orders", sql(count))
    ops("backup", "demo")
    sql("DELETE FROM orders")
    note("command", "DELETE FROM orders")
    note("orders", sql(count))
    ops("restore", "demo", "latest")
    ops("restore", "demo", "latest", "--yes")
    note("orders", sql(count))


scene, target = sys.argv[1:]
{"release": release, "incident": incident, "backup": backup}[scene]()
running = False
time.sleep(0.5)
length = now()
timeline = [dict(traffic[step]) for step in range(int(length / STEP) + 1)] if traffic else []
with open(target, "w") as file:
    json.dump({"step": STEP, "length": length, "events": events, "traffic": timeline}, file, ensure_ascii=False, separators=(",", ":"))
    file.write("\n")
