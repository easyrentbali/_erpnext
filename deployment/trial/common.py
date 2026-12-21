"""Private deployment state and data-only configuration helpers."""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import tempfile

STATE = Path.home() / ".local/state/accounting-trial"
DEPLOYMENT_ENV = Path.home() / ".env.deployment"


def read_env(path: Path, *, deployment: bool = False) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if not match:
            continue
        key, value = match.groups()
        if deployment and value.startswith(("'", '"')):
            value = ast.literal_eval(value)
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if not isinstance(value, str) or "\n" in value or "\r" in value:
            continue
        values[key] = value
    return values


def private_write(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise ValueError("Private destination must not be a symlink")
    fd, name = tempfile.mkstemp(prefix=".accounting-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as output:
            output.write(value)
            output.flush()
            os.fsync(output.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def private_json(path: Path, value: object) -> None:
    private_write(path, json.dumps(value, indent=2) + "\n")


def update_deployment(values: dict[str, str]) -> None:
    current = read_env(DEPLOYMENT_ENV, deployment=True)
    updated = {**current, **values}
    for key, value in updated.items():
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or any(x in value for x in "\r\n"):
            raise ValueError("Invalid deployment setting")
    private_write(DEPLOYMENT_ENV, "# Private deployment configuration; never commit or source.\n" +
                  "".join(f"{key}={value!r}\n" for key, value in updated.items()))


def remove_deployment(keys: set[str]) -> None:
    current = read_env(DEPLOYMENT_ENV, deployment=True)
    updated = {key: value for key, value in current.items() if key not in keys}
    private_write(DEPLOYMENT_ENV, "# Private deployment configuration; never commit or source.\n" +
                  "".join(f"{key}={value!r}\n" for key, value in updated.items()))
