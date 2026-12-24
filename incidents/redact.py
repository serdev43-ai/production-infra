"""Removes secrets and personal data from logs before they leave the server."""

import re

RULES = [
    # Private keys take several lines.
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "[key]"),
    # postgresql://user:password@host
    (re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s:/@]*:)[^\s@]+@", re.I), r"\1[secret]@"),
    (re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]*"), "[token]"),
    (re.compile(r"\b(?:sk-ant-|sk-|ghp_|gho_|ghs_|github_pat_|xox[abp]-|AKIA|AIza|glpat-)[\w-]{8,}"), "[token]"),
    # Telegram bots: 123456789:AA...
    (re.compile(r"\b(?:bot)?\d{6,12}:[\w-]{30,}"), "[token]"),
    (re.compile(r"((?:authorization|proxy-authorization)\"?\s*[:=]\s*\"?(?:bearer|basic)?\s*)[^\s\",;]+", re.I), r"\1[secret]"),
    (re.compile(r"(\b(?:set-)?cookie\"?\s*[:=]\s*\"?)[^\"\n]+", re.I), r"\1[secret]"),
    (re.compile(r"([\w-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)[\w-]*[\"']?\s*(?:=>|[:=])\s*[\"']?)[^\s\"',;&)]+", re.I), r"\1[secret]"),
    (re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
    (re.compile(r"\+\d[\d ()-]{8,}\d"), "[phone]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[number]"),
    (re.compile(r"\b(?!10\.|127\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)(?:\d{1,3}\.){3}\d{1,3}\b"), "[ip]"),
]


def redact(text):
    for pattern, replacement in RULES:
        text = pattern.sub(replacement, text)
    return text
