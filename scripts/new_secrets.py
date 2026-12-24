#!/usr/bin/env python3
"""Creates ansible/secrets.yml: random passwords are ready, the empty lines are for you. An existing file is never touched."""

import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
TARGET = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "ansible" / "secrets.yml"


def random():
    return secrets.token_urlsafe(24)


def applications():
    for example in sorted(ROOT.glob("apps/*/.env.example")):
        yield f"  {example.parent.name}:"
        for line in example.read_text().splitlines():
            name, equals, value = line.partition("=")
            if equals and name.replace("_", "").isalnum() and name.isupper():
                yield f'    {name}: "{random() if name.endswith("PASSWORD") else value}"'
            elif line:
                yield f"    {line}"


TEXT = f"""# Not for git. Keep a copy in a password manager: without backups.password the backups cannot be read.
acme_email: ""

# ssh-keygen -t ed25519 -N '' -C ci -f deploy_key: the .pub text goes here, the other file to the GitHub secret DEPLOY_KEY.
deploy_public_key: ""

# Closed panels, for example pipeline.<domain>
panel: {{ user: admin, password: "{random()}" }}
# https://grafana.<domain>, user admin
grafana_password: "{random()}"

# Images: ghcr.io/<owner>. For private images also a token with the right read:packages.
registry: {{ address: "ghcr.io/", user: "", token: "" }}

# Alerts. Empty: only in Grafana.
telegram: {{ bot_token: "", chat_id: "" }}
# An address from healthchecks.io or a similar service: it writes to you when the whole server is silent.
heartbeat_url: ""
# Explanations of incidents by Claude. Empty: simple rules, free.
anthropic_api_key: ""

# Storage outside of the server, for example s3:https://nbg1.your-objectstorage.com/<bucket>
backups: {{ repository: "", access_key: "", secret_key: "", password: "{random()}" }}

apps:
"""

if __name__ == "__main__":
    if TARGET.exists():
        sys.exit(f"{TARGET} already exists, nothing was changed")
    TARGET.touch(mode=0o600)
    TARGET.write_text(TEXT + "\n".join(applications()) + "\n")
    print(f"Created {TARGET}. Fill in the empty lines.")
