#!/usr/bin/env python3
"""Gives the page the same rules as the incident service: exports them from the Python code together with expected answers for the tests.

python3 demo-page/export_rules.py           writes rules.json and test/expected.json
python3 demo-page/export_rules.py --check   fails when they are out of date
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "incidents"))

import explain  # noqa: E402
import redact  # noqa: E402

LOGS = [
    "09:12:01 web: started\n09:12:44 web: psycopg.OperationalError: FATAL: sorry, too many clients already",
    "write failed: No space left on device",
    "worker: Out of memory: killed process 812",
    'connect postgresql://shop:Qw3rty@db:5432/shop\nFATAL: password authentication failed for user "shop"',
    'psycopg.errors.UndefinedColumn: column "discount" does not exist',
    "connect ECONNREFUSED 172.18.0.4:6379",
    "requests.exceptions.ReadTimeout: read timed out (30 s)",
    "Traceback (most recent call last):\nKeyError: 'order'",
    "redis: query timeout (ms): 500, oom policy: return",
    'Authorization: Bearer abc.def-123, {"password":"hunter2","user":"a"} API_KEY=k-778899',
    "key sk-ant-api03-abcdefgh12345678 rejected: 401 Unauthorized",
    "set-cookie: session=deadbeef; Path=/",
    "customer anna.k@gmail.com, +380 67 123 45 67, card 4111 1111 1111 1111 from 93.184.216.34, local 10.0.0.5",
    "eyJhbGciOi.eyJzdWIiOi.SflKxwRJ",
    "-----BEGIN PRIVATE KEY-----\nMIIEv\nabc\n-----END PRIVATE KEY-----\nafter",
    "пароль не підійшов, лист від олена@example.com, DB_PASSWORD=секрет123 і далі",
]


def rules():
    return {
        "redact": [{"pattern": pattern.pattern, "flags": ("i" if pattern.flags & re.I else "") + ("s" if pattern.flags & re.S else ""), "to": to} for pattern, to in redact.RULES],
        "explain": [{"pattern": pattern, "uk": uk, "en": en} for pattern, uk, en in explain.RULES],
    }


def expected():
    cases = []
    for language in ("uk", "en"):
        explain.LANGUAGE = language
        for index, log in enumerate(LOGS):
            clean = redact.redact(log)
            facts = {"last deploy": "version abc123, 4 minutes ago"} if index % 2 else {}
            incident = {"app": "shop", "alerts": [{"summary": "Shop is down"}], "facts": facts, "logs": clean.splitlines()}
            cases.append({"language": language, "log": log, "clean": clean, "facts": facts, "answer": explain.by_rules(incident)})
    return cases


for name, content in {"rules.json": rules(), "test/expected.json": expected()}.items():
    file = HERE / name
    text = json.dumps(content, ensure_ascii=False, indent=1) + "\n"
    if "--check" not in sys.argv:
        file.parent.mkdir(exist_ok=True)
        file.write_text(text)
    elif file.read_text() != text:
        sys.exit(f"{name} is out of date: run python3 demo-page/export_rules.py")
