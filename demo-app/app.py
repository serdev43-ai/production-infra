"""A tiny shop that shows how the infrastructure treats an application: web, background job, database, migrations."""

import json
import os
import signal
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg

VERSION = os.environ.get("VERSION", "dev")
DATABASE = os.environ["DATABASE_URL"]
failing = False


def query(sql, *args):
    with psycopg.connect(DATABASE, connect_timeout=3) as connection:
        cursor = connection.execute(sql, args)
        return cursor.fetchall() if cursor.description else []


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Demo shop</title><style>body{{font:18px/1.5 system-ui;max-width:36rem;margin:15vh auto;padding:0 1rem;color:#16202b}}
b{{font-size:3rem;display:block;line-height:1.2}}</style><p>Orders received</p><b>{orders}</b><p>Version {version}</p></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            self.route()
        except Exception:
            traceback.print_exc()
            self.reply(500, "Internal error")

    def route(self):
        if self.path == "/api/health":
            query("SELECT 1")
            # A version with "broken" in its name shows what happens to a bad release.
            return self.reply(500 if "broken" in VERSION else 200, json.dumps({"version": VERSION}), "application/json")
        if failing:
            raise psycopg.OperationalError('connection to server at "db" failed: FATAL: sorry, too many clients already')
        if self.path == "/api/orders":
            return self.reply(200, json.dumps({"orders": query("SELECT count(*) FROM orders")[0][0], "version": VERSION}), "application/json")
        if self.path == "/slow":
            time.sleep(3)
            return self.reply(200, "done")
        if self.path == "/":
            return self.reply(200, PAGE.format(orders=query("SELECT count(*) FROM orders")[0][0], version=VERSION), "text/html; charset=utf-8")
        self.reply(404, "Not found")

    def reply(self, status, body, kind="text/plain"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, message, *args):
        if "/api/health" not in self.path:
            print(message % args, flush=True)


def web():
    server = ThreadingHTTPServer(("", 8000), Handler)
    server.daemon_threads = False  # requests that have started are finished before the exit

    def toggle(*_):
        global failing
        failing = not failing
        print(f"demo failure: {'on' if failing else 'off'}", flush=True)

    signal.signal(signal.SIGUSR1, toggle)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    server.serve_forever()
    server.server_close()


def job():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    while True:
        query("INSERT INTO orders (version) VALUES (%s)", VERSION)
        time.sleep(5)


def setup():
    query("CREATE TABLE IF NOT EXISTS orders (id bigserial PRIMARY KEY, version text NOT NULL, created_at timestamptz NOT NULL DEFAULT now())")


if __name__ == "__main__":
    {"web": web, "job": job, "setup": setup}[sys.argv[1]]()
