#!/usr/bin/env python3
"""The only thing that the SSH key of CI can start: deploy, rollback or status. No shell is involved."""

import os
import re
import sys

APP = re.compile(r"[a-z][a-z0-9-]{0,40}")
VERSION = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}")


def parse(command):
    words = (command or "").split()
    match words:
        case ["status"] | ["rollback", _] | ["rollback", _, _] | ["deploy", _, _]:
            pass
        case _:
            return None
    if words[1:] and not APP.fullmatch(words[1]):
        return None
    if words[2:] and not VERSION.fullmatch(words[2]):
        return None
    return words


if __name__ == "__main__":
    allowed = parse(os.environ.get("SSH_ORIGINAL_COMMAND"))
    if not allowed:
        sys.exit("Allowed: deploy <app> <version>, rollback <app> [version], status")
    os.execv("/usr/bin/sudo", ["sudo", "/usr/local/bin/ops", *allowed])
