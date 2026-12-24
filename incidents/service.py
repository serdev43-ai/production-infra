"""Explains alerts: collects the last logs and numbers, asks an LLM what broke, sends the answer to Telegram.

It only reads. There is no way to run a command from here, whatever the logs or the model say.
"""

import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter, deque
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import explain
from redact import redact

LOKI = os.environ.get("LOKI_URL", "http://loki:3100")
PROMETHEUS = os.environ.get("PROMETHEUS_URL", "http://prometheus:9090")
TELEGRAM_API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
STAND = os.environ.get("STAND") == "true"
LIMIT = int(os.environ.get("EXPLANATIONS_PER_HOUR", "10"))
MAX_LOG_CHARS = 24_000
NAME = re.compile(r"[a-z][a-z0-9-]{0,40}")

counters = Counter()
recent = deque()  # times of explanations in the last hour
inbox = deque(maxlen=50)  # the stand only: messages that Telegram would show
lock = threading.Lock()


def fetch(url, body=None, timeout=10):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


# --- facts --------------------------------------------------------------------


def logs(app, minutes=15):
    """The end of the logs, lines with errors first in importance: noise must not push them out."""
    if app == "server" or not NAME.fullmatch(app):
        selector = '{app="platform"}'
    else:
        selector = f'{{app="{app}"}}'
    end = time.time()
    lines = []
    trouble = "(?i)(error|exception|traceback|fatal|panic|refused|timeout|timed out|denied|killed|no space|out of memory|cannot|failed)"
    for query, limit in ((f"{selector} |~ `{trouble}`", 80), (selector, 60)):
        parameters = urllib.parse.urlencode({"query": query, "limit": limit, "direction": "backward", "start": int((end - minutes * 60) * 1e9), "end": int(end * 1e9)})
        for stream in fetch(f"{LOKI}/loki/api/v1/query_range?{parameters}")["data"]["result"]:
            lines += [(int(at), stream["stream"].get("service", "?"), line) for at, line in stream["values"]]
    return compact(sorted(set(lines)))


def compact(lines):
    """Repeated lines become one with a counter, secrets are cut out, the size is limited."""
    result = []
    for at, service, line in lines:
        text = redact(line.strip())[:1500]
        shape = re.sub(r"\d+", "0", text)
        if result and result[-1]["shape"] == shape and result[-1]["service"] == service:
            result[-1]["count"] += 1
            continue
        result.append({"at": at, "service": service, "text": text, "shape": shape, "count": 1})
    output = []
    size = 0
    for item in reversed(result):
        times = f" (x{item['count']})" if item["count"] > 1 else ""
        row = f"{time.strftime('%H:%M:%S', time.localtime(item['at'] / 1e9))} {item['service']}: {item['text']}{times}"
        size += len(row)
        if size > MAX_LOG_CHARS:
            break
        output.append(row)
    return output[::-1]


def number(query):
    result = fetch(f"{PROMETHEUS}/api/v1/query?{urllib.parse.urlencode({'query': query})}")["data"]["result"]
    return result[0] if result else None


def facts(app):
    """Numbers that a person on duty would look at first."""
    found = {}
    if NAME.fullmatch(app) and app != "server":
        deployed = number(f'time() - app_deployed_timestamp_seconds{{app="{app}"}}')
        if deployed:
            found["last deploy"] = f"version {deployed['metric'].get('version')}, {float(deployed['value'][1]) / 60:.0f} minutes ago"
        for title, query in {
            "site answers now (1 yes, 0 no)": f'max(probe_success{{app="{app}"}})',
            "requests per second": f'app:requests:rate2m{{app="{app}"}}',
            "failed requests per second": f'app:errors:rate2m{{app="{app}"}}',
            "95% of answers are faster than, s": f'app:latency:p95{{app="{app}"}}',
        }.items():
            value = number(query)
            if value and value["value"][1] != "NaN":
                found[title] = f"{float(value['value'][1]):.2f}"
    for title, query in {
        "server memory used, %": "100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)",
        "server disk used, %": 'max(100 * (1 - node_filesystem_avail_bytes{mountpoint=~"/|/var/lib/docker"} / node_filesystem_size_bytes{mountpoint=~"/|/var/lib/docker"}))',
        "server load, 5 minutes": "node_load5",
    }.items():
        value = number(query)
        if value:
            found[title] = f"{float(value['value'][1]):.1f}"
    return found


# --- incident -----------------------------------------------------------------


def allowed():
    """Protects the budget: a storm of alerts must not become a storm of paid requests."""
    with lock:
        while recent and recent[0] < time.time() - 3600:
            recent.popleft()
        if len(recent) >= LIMIT:
            return False
        recent.append(time.time())
        return True


def handle(notice):
    alerts = [alert for alert in notice.get("alerts", []) if alert.get("status") == "firing"]
    if not alerts:
        return None
    app = alerts[0]["labels"].get("app") or "server"
    if not allowed():
        counters["skipped"] += 1
        return None
    incident = {"app": app, "alerts": [{"name": item["labels"].get("alertname"), "summary": item.get("annotations", {}).get("summary", "")} for item in alerts]}
    for key, collect in (("facts", facts), ("logs", logs)):
        try:
            incident[key] = collect(app)
        except Exception as error:  # a broken Loki is a fact worth telling, not a reason to be silent
            incident[key] = {} if key == "facts" else []
            print(f"cannot read {key}: {error}", flush=True)
    answer = explain.explain(incident)
    counters[answer["by"]] += 1
    # The same text goes to the log, so Grafana keeps the history of incidents.
    print(json.dumps({"incident": app, "alerts": [item["name"] for item in incident["alerts"]], **answer}, ensure_ascii=False), flush=True)
    send(message(app, answer))
    return answer


def message(app, answer):
    checks = "\n".join(f"{index}. {escape(step)}" for index, step in enumerate(answer["checks"], 1))
    uk = explain.LANGUAGE == "uk"
    sure = {"high": "", "medium": "", "low": " (здогад)" if uk else " (a guess)"}[answer["confidence"]]
    author = {"rules": "Без моделі, за правилами" if uk else "Rules, no model"}.get(answer["by"], answer["by"])
    titles = ("Що сталося", "Ймовірна причина", "Що перевірити") if uk else ("What happened", "Probable cause", "What to check")
    return (
        f"🔎 <b>{escape(app)}</b>\n<b>{titles[0]}:</b> {escape(answer['what'])}\n<b>{titles[1]}{sure}:</b> {escape(answer['cause'])}\n"
        f"<b>{titles[2]}:</b>\n{checks}\n<i>{escape(author)}</i>"
    )


def send(text):
    if not TOKEN:
        return
    for attempt in range(3):
        try:
            fetch(f"{TELEGRAM_API}/bot{TOKEN}/sendMessage", {"chat_id": CHAT, "text": text[:4000], "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}})
            return
        except OSError as error:
            # The address contains the token, so only the kind of the error is printed.
            print(f"telegram: {type(error).__name__} {getattr(error, 'code', '')}", flush=True)
            time.sleep(2**attempt)
    counters["not_sent"] += 1


# --- http ---------------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if size > 1_000_000:
            return self.reply(413, "")
        try:
            body = json.loads(self.rfile.read(size))
        except ValueError:
            return self.reply(400, "")
        if self.path == "/alerts":
            # Alertmanager waits only a few seconds, the model needs more.
            threading.Thread(target=self.server.handle_alert, args=(body,), daemon=True).start()
            return self.reply(202, "{}")
        if STAND and self.path.startswith("/telegram/bot"):
            inbox.append({"at": time.strftime("%H:%M"), "text": body.get("text", "")})
            return self.reply(200, json.dumps({"ok": True, "result": {"message_id": len(inbox), "date": int(time.time()), "chat": {"id": 1, "type": "private"}}}))
        self.reply(404, "")

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, "{}")
        if self.path == "/metrics":
            lines = ["# TYPE incident_explanations_total counter"]
            lines += [f'incident_explanations_total{{result="{name}"}} {count}' for name, count in sorted(counters.items())]
            return self.reply(200, "\n".join(lines) + "\n", "text/plain; version=0.0.4")
        if STAND and self.path == "/":
            return self.reply(200, page(), "text/html; charset=utf-8")
        self.reply(404, "")

    def reply(self, status, body, kind="application/json"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def page():
    """The stand has no Telegram. This page shows what would arrive there."""
    messages = "".join(f'<div class="m">{item["text"].strip()}<time>{item["at"]}</time></div>' for item in inbox)
    return f"""<!doctype html><html lang="uk"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="5">
<title>Alerts</title><style>
body{{margin:0;background:#d5e3ea;color:#14212b;font:16px/1.45 system-ui,sans-serif}}
header{{position:sticky;top:0;background:#fff;padding:12px 20px;border-bottom:1px solid #c0d0d9}} header small{{display:block;color:#53656f}}
main{{max-width:620px;margin:auto;padding:20px;display:flex;flex-direction:column;gap:8px}}
.m{{background:#fff;border-radius:12px 12px 12px 3px;padding:9px 13px;white-space:pre-line;overflow-wrap:anywhere}} time{{display:block;text-align:right;font-size:12px;color:#53656f}}
</style><header><strong>Server alerts</strong><small>Local stand: these messages would arrive in Telegram</small></header>
<main>{messages or "<p>No alerts yet.</p>"}</main></html>"""


class Server(ThreadingHTTPServer):
    daemon_threads = True

    @staticmethod
    def handle_alert(notice):
        try:
            handle(notice)
        except Exception as error:
            counters["failed"] += 1
            print(f"explanation failed: {type(error).__name__}: {error}", flush=True)


if __name__ == "__main__":
    print(f"incidents: {explain.name()}, telegram {'on' if TOKEN else 'off'}", flush=True)
    Server(("", 8000), Handler).serve_forever()
