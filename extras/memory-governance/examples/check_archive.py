#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check one file in an existing ZIP or wheel against its source. For trusted local builds."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random
import zipfile
import zlib

LIMIT = 16 * 1024 * 1024


def read_file(path):
    if not path.is_file():
        raise ValueError("missing input")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if not data or len(data) > LIMIT:
        raise ValueError("empty or oversized input")
    return data


def sample(member, content):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.comment = b"local calibration"
        archive.writestr(zipfile.ZipInfo(member), content)
    return buffer.getvalue()


def matches(data, member, expected):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = [entry for entry in archive.infolist() if entry.filename == member]
        if len(entries) != 1 or entries[0].file_size != len(expected):
            return False
        with archive.open(entries[0]) as stream:
            return stream.read(len(expected) + 1) == expected


def evaluate(source, member, target, check=matches):
    """Calibrate the same check on a good copy and a one-byte change before trusting its answer."""
    if not source or not target or not member or member.endswith("/") or "\x00" in member:
        return {"status": "unknown", "reason": "missing input or invalid member"}
    changed = bytes([source[0] ^ 1]) + source[1:]
    items = [("good", sample(member, source)), ("bad", sample(member, changed)), ("target", target)]
    digests = {name: hashlib.sha256(data).hexdigest() for name, data in items}
    report = dict(status="unknown", member=member, source_sha256=hashlib.sha256(source).hexdigest(),
                  archive_sha256=digests)
    if len(set(digests.values())) != 3:
        return dict(report, reason="the target repeats a control")
    random.SystemRandom().shuffle(items)
    try:
        observations = {name: check(data, member, source) for name, data in items}
    except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error):
        return dict(report, reason="could not read the archive member")
    if any(type(value) is not bool for value in observations.values()):
        return dict(report, reason="incomplete observation")
    report["observations"] = observations
    if not observations["good"] or observations["bad"]:
        return dict(report, reason="the check failed calibration")
    report["status"] = "match" if observations["target"] else "mismatch"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("member", help="exact path inside the archive")
    args = parser.parse_args()
    try:
        result = evaluate(read_file(args.source), args.member, read_file(args.archive))
    except (OSError, ValueError, OverflowError):
        result = dict(status="unknown", reason="check the input files and member name")
    print(json.dumps(result, sort_keys=True))
    return {"match": 0, "mismatch": 1, "unknown": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
