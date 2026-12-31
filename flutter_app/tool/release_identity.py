"""Validate release version inputs and the origin in the built APK.

No credentials, signing or device access. The device's installed version must
still be reviewed independently; the prior version is an operator input.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_MAX_CODE = 2_100_000_000
_VERSION_NAME = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}(?:[-+][A-Za-z0-9.-]+)?\Z")
_VERSION_CODE = re.compile(r"[1-9][0-9]{0,9}\Z")


def validate_version(name: str, code: str, prior: str) -> None:
    if not _VERSION_NAME.fullmatch(name):
        raise ValueError("Invalid approved release version name")
    if not _VERSION_CODE.fullmatch(code) or not _VERSION_CODE.fullmatch(prior):
        raise ValueError("Invalid approved release version code")
    if not 1 <= int(prior) < int(code) <= _MAX_CODE:
        raise ValueError("Release code must exceed reviewed prior code and remain within Android maximum")


def validate_origin_dump(resources: str, expected: str) -> None:
    # Require one resource entry and exactly one default literal value. A
    # localized/overlay duplicate or a resource reference is not evidence.
    header = re.compile(r"^\s*resource 0x[0-9a-f]+ string/gb_private_desk_origin\s*$", re.M)
    headers = list(header.finditer(resources))
    if len(headers) != 1:
        raise ValueError("Missing or ambiguous embedded Desk origin")
    rest = resources[headers[0].end():].splitlines()
    values = []
    for line in rest:
        if not line.strip():
            continue
        if line.lstrip().startswith("resource ") or line.lstrip().startswith("type ") or line.lstrip().startswith("Package "):
            break
        values.append(line)
    if len(values) != 1:
        raise ValueError("Unexpected Desk origin resource configuration")
    literal = re.fullmatch(r'\s*\(\) "([^"\r\n]+)"\s*', values[0])
    if literal is None or literal.group(1) != expected:
        raise ValueError("Embedded Desk origin does not match the approved origin")


def main(argv: list[str]) -> None:
    if len(argv) == 4 and argv[0] == "version":
        validate_version(*argv[1:])
    elif len(argv) == 3 and argv[0] == "origin":
        validate_origin_dump(Path(argv[1]).read_text(encoding="utf-8"), argv[2])
    else:
        raise ValueError("Invalid release identity check arguments")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
