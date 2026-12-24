#!/usr/bin/env python3
"""Creates secrets/<app>.env with random passwords, to try the real applications on the local stand. Existing files stay."""

import secrets
from pathlib import Path

ROOT = Path(__file__).parents[1]
FIXED = {"ADMIN_EMAIL": "admin@example.test", "OPERATOR_EMAIL": "operator@example.test"}

for example in sorted(ROOT.glob("apps/*/.env.example")):
    target = ROOT / "secrets" / f"{example.parent.name}.env"
    if target.exists():
        continue
    lines = []
    for line in example.read_text().splitlines():
        name, equals, value = line.partition("=")
        if equals and not value and name.isupper():
            value = FIXED.get(name) or (secrets.token_hex(16) if name.endswith("PASSWORD") else "")
            line = f"{name}={value}"
        lines.append(line)
    target.parent.mkdir(exist_ok=True)
    target.write_text("\n".join(lines) + "\n")
    target.chmod(0o600)
    print(f"created secrets/{target.name}")
