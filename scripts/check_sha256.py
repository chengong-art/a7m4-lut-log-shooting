#!/usr/bin/env python3
"""Offline-only file identity check; not a firmware safety or installation check."""
from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path

PRESETS: dict[str, str] = {
    "official-602-bodydata": "ad6df47a0a93a46336b9920a0d8891d0c766f8c96fa68ebda8685f6c21621188",
    "official-602-libobj": "0d4957f95e73b3ab643ef584c53f37de71098d3e353de15d3088651710ca2ba6",
    "xc-60489debb-appfw": "0de401914d89f772c695b72c7d43a0d93c819050fbd19dfaa067018e4f8034b3",
    "xc-60489debb-cpapp": "9a1a0e03906a6a3fe473959603146118177f0b9d0d18ee11c04a80ce959645db",
    "xc-60489debb-libmpr": "27de47c38d7c8b89cbf54168c25a568b3985d2542c01d9ac424b0e770dc7abe7",
    "xc-60489debb-librawrec": "8ca8372b1b018123f9984a3a0d829f5c0f12435e3e42b9a6fc91f0fced49be50",
    "xc-60489debb-librawrec-core": "0bf9aa952f7e0ffc194b30fb7d03739fa1a06d037da52da8ff7d9fc4b732804d",
    "cineei-only-appfw": "9177a3ea2edc73ec441140d7bc6f1e0103e64bfdbd39eb69eb9481bde900457e",
    "cineei-only-cpapp": "dc9d12055221104df2ac821c5cbc23a848774d5ef679d28b217025fdf66ef783",
    "unified-appfw": "3f61be26892befea5466ebc599ff0dc9811eb5cb3f73906f0a00904ce484339b",
    "unified-cpapp": "2d3bd7c436697599058bc96ddec13ef323711af517ca90d2717f2e63c42bd811",
    "unified-libmpr": "a3e0c502a343a9ec4d8ef588d77b8cde4b51aef32e56194a91bac78cc7cf7bf1",
    "unified-libobj": "56a0ccd6ef8257999c50fc828fdcec27663479f76025800232fe967bc9d09d7d",
    "legacy-v3e2-once-fdat": "22e8bf6a7039f6aed375b8c0bdf6c284cf0c0f83ff9a72d089ff007ba82e7a5f",
}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--list-presets", action="store_true", help="List known SHA-256 preset names and exit")
    p.add_argument("file", nargs="?", type=Path, help="Path to file to hash")
    p.add_argument("expected_sha256", nargs="?", help="64 hexadecimal digits OR a preset name from --list-presets")
    a = p.parse_args()

    if a.list_presets:
        for k, v in PRESETS.items():
            print(f"{k:28s} {v}")
        return 0

    if not a.file or not a.expected_sha256:
        p.error("provide <file> <expected_sha256|preset> or --list-presets")

    expected = PRESETS.get(a.expected_sha256, a.expected_sha256)
    if not re.fullmatch("[0-9a-fA-F]{64}", expected):
        p.error("expected 64 hexadecimal SHA256 characters or a known preset name (--list-presets)")

    h = hashlib.sha256()
    with a.file.open("rb") as f:
        for data in iter(lambda: f.read(1024 * 1024), b""):
            h.update(data)
    actual = h.hexdigest()
    print(f"{actual}  {a.file}")
    return 0 if actual == expected.lower() else 1


if __name__ == "__main__":
    raise SystemExit(main())
