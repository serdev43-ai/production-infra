import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import explain
import pytest
import service
from redact import redact


@pytest.mark.parametrize(
    ("line", "secret"),
    [
        ("connect postgresql://support:Qw3rty@db:5432/support", "Qw3rty"),
        ("Authorization: Bearer abc.def-123", "abc.def-123"),
        ('{"password":"hunter2","user":"a"}', "hunter2"),
        ("DB_PASSWORD=hunter2 started", "hunter2"),
        ("'api_key' => 'k-778899'", "k-778899"),
        ("key sk-ant-api03-abcdefgh12345678 rejected", "sk-ant-api03"),
        ("POST https://api.telegram.org/bot123456789:AAEhBOweik6ad9r_QXMENQjcrGbqCr4K-bc/sendMessage", "AAEhBO"),
        ("set-cookie: session=deadbeef; Path=/", "deadbeef"),
        ("customer anna.k@gmail.com wrote", "anna.k"),
        ("call +380 67 123 45 67 back", "123 45"),
        ("card 4111 1111 1111 1111", "1111"),
        ("client 93.184.216.34 refused", "93.184"),
        ("eyJhbGciOi.eyJzdWIiOi.SflKxwRJ", "SflKx"),
        ("-----BEGIN PRIVATE KEY-----\nMIIEv\nabc\n-----END PRIVATE KEY-----", "MIIEv"),
    ],
)
def test_secrets_never_leave_the_server(line, secret):
    assert secret not in redact(line)


def test_useful_text_stays():
    line = '2026-12-24 07:30:11 connection to server at "db" (172.18.0.2), port 5432 failed: FATAL: too many clients, order SV-10234'
    assert redact(line) == line


def test_repeated_lines_are_counted_and_the_end_is_kept(monkeypatch):
    lines = [(index * 10**9, "web", f"error {index}") for index in range(50)] + [(99 * 10**9, "db", "last")]
    first, last = service.compact(lines)
    assert first.endswith("(x50)") and last.endswith("db: last")
    monkeypatch.setattr(service, "MAX_LOG_CHARS", 200)
    long = service.compact([(index * 10**9, "web", "abcdefgh"[index] * 90) for index in range(8)])
    assert len(long) == 1 and "hhh" in long[0]


INCIDENT = {
    "app": "shop",
    "alerts": [{"name": "SiteDown", "summary": "Сайт shop не відповідає"}],
    "facts": {"last deploy": "version abc123, 4 minutes ago"},
    "logs": ["10:00:00 web: started", "10:00:05 web: psycopg.OperationalError: connection refused"],
}


def test_rules_name_the_line_and_suggest_a_rollback_after_a_deploy():
    answer = explain.by_rules(INCIDENT)
    assert "connection refused" in answer["cause"] and answer["confidence"] == "medium"
    assert answer["checks"][0].startswith("ops rollback shop") and len(answer["checks"]) <= 4
    old = explain.by_rules({**INCIDENT, "facts": {}, "logs": []})
    assert old["confidence"] == "low" and not any("rollback" in step for step in old["checks"])


def test_rules_do_not_see_a_problem_in_a_setting():
    line = "10:00:00 redis: query timeout (ms): 500, oom policy: return"
    assert explain.by_rules({**INCIDENT, "logs": [line]})["confidence"] == "low"


class FakeClaude:
    """Checks the request the way the API would and gives a prepared answer."""

    def __init__(self, answer, stop_reason="end_turn"):
        self.beta = self.messages = self
        self.answer, self.stop_reason = answer, stop_reason

    def create(self, **request):
        self.request = request
        if isinstance(self.answer, Exception):
            raise self.answer
        block = type("Block", (), {"type": "text", "text": json.dumps(self.answer)})
        return type("Response", (), {"stop_reason": self.stop_reason, "content": [block]})


GOOD = {"what": "Сайт лежить", "cause": "База недоступна", "confidence": "high", "checks": ["a", "b", "c", "d", "e"]}


def test_claude_explains(monkeypatch):
    fake = FakeClaude(GOOD)
    monkeypatch.setattr(explain, "_client", fake)
    monkeypatch.setattr(explain, "DRIVER", "claude")
    answer = explain.explain(INCIDENT)
    assert answer["by"] == explain.MODEL and len(answer["checks"]) == 4
    # Logs go only as data in the message of the user, and the model gets no tools at all.
    assert "connection refused" in fake.request["messages"][0]["content"] and "connection refused" not in fake.request["system"]
    assert "tools" not in fake.request


@pytest.mark.parametrize("fake", [FakeClaude(TimeoutError("slow")), FakeClaude(GOOD, "refusal"), FakeClaude({**GOOD, "checks": []})])
def test_without_claude_the_rules_answer(monkeypatch, fake):
    monkeypatch.setattr(explain, "_client", fake)
    monkeypatch.setattr(explain, "DRIVER", "claude")
    assert explain.explain(INCIDENT)["by"] == "rules"


@pytest.fixture
def world(monkeypatch):
    """Loki, Prometheus and Telegram in one local server."""
    seen = []

    class Fake(BaseHTTPRequestHandler):
        def do_GET(self):
            if "loki" in self.path:
                seen.append(self.path)
                values = [["1766561400000000000", "<b>fatal</b>: password=hunter2 connection refused"]]
                body = {"data": {"result": [{"stream": {"service": "web"}, "values": values}]}}
            else:
                body = {"data": {"result": []}}
            self.answer(body)

        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.answer({"ok": True})

        def answer(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    for name, value in {"LOKI": address, "PROMETHEUS": address, "TELEGRAM_API": address, "TOKEN": "t", "CHAT": "1"}.items():
        monkeypatch.setattr(service, name, value)
    service.recent.clear()
    yield seen
    server.shutdown()


def alert(app="shop", status="firing"):
    return {"alerts": [{"status": status, "labels": {"alertname": "SiteDown", "app": app}, "annotations": {"summary": "Сайт <shop> лежить"}}]}


def test_from_an_alert_to_a_message(world):
    service.handle(alert())
    text = world[-1]["text"]
    assert "hunter2" not in text
    # Text from logs cannot add links or formatting to the message.
    assert "&lt;b&gt;fatal" in text and "&lt;shop&gt;" in text


def test_a_strange_name_cannot_change_the_query(world):
    service.handle(alert('x"} or {app="y'))
    assert all("%22y" not in path for path in world if isinstance(path, str))


def test_recovery_and_storms_cost_nothing(world, monkeypatch):
    assert service.handle(alert(status="resolved")) is None
    monkeypatch.setattr(service, "LIMIT", 2)
    assert [bool(service.handle(alert())) for _ in range(4)] == [True, True, False, False]


def test_a_dead_loki_does_not_silence_the_explanation(world, monkeypatch):
    monkeypatch.setattr(service, "LOKI", "http://127.0.0.1:9")
    assert service.handle(alert())["confidence"] == "low"
