#!/usr/bin/env python3
"""Standalone offline patch applicator for Sony ILCE-7M4 (A7 IV) 6.02:
  - --cineei-only : Applies Phase 10 Cine EI onto Latest xcsilent/a7iv-video-extensions (60489debb).
  - --unified     : Applies Phase 10 Cine EI + ER C1 (M04/M10/M13/M14) + ER M20 (Waveform V2 + Level)
                    + ER M18 (LCD Display Color Calibration + libObj + 34 UXC banks) onto Latest XC.

Strictly offline, pure Python 3 standard library (zero external dependencies).
Does NOT bundle or distribute Sony proprietary binaries.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PATCHES_DIR = REPO_ROOT / "patches"


def sha256_bytes(data: bytes | bytearray) -> str:
    return hashlib.sha256(data).hexdigest()


def apply_patch_list(
    base_bytes: bytes,
    patches: list[dict[str, Any]],
    *,
    tag: str,
) -> tuple[bytes, dict[str, Any]]:
    out = bytearray(base_bytes)
    touched: dict[int, str] = {}
    layer_counts: dict[str, int] = {}
    layer_bytes: dict[str, int] = {}

    for p in patches:
        pid = f"{p.get('layer', 'patch')}:{p['id']}"
        fo = int(p["file_offset"], 0) if isinstance(p["file_offset"], str) else int(p["file_offset"])
        exp = bytes.fromhex(p["expected_hex"])
        new = bytes.fromhex(p["new_hex"])
        if len(exp) != len(new):
            raise RuntimeError(f"{tag}: {pid} length mismatch ({len(exp)} vs {len(new)})")
        if fo < 0 or fo + len(exp) > len(base_bytes):
            raise RuntimeError(f"{tag}: {pid} offset {hex(fo)}+{len(exp)} out of bounds ({len(base_bytes)})")
        got = bytes(base_bytes[fo:fo + len(exp)])
        if got != exp:
            raise RuntimeError(
                f"{tag}: pre-guard mismatch at {pid} (fo={hex(fo)}): "
                f"expected {exp[:16].hex()}..., got {got[:16].hex()}..."
            )
        for idx in range(fo, fo + len(new)):
            if idx in touched:
                raise RuntimeError(f"{tag}: byte overlap at fo={hex(idx)}: {touched[idx]} vs {pid}")
            touched[idx] = pid
        out[fo:fo + len(new)] = new
        layer = p.get("layer", "patch")
        layer_counts[layer] = layer_counts.get(layer, 0) + 1
        layer_bytes[layer] = layer_bytes.get(layer, 0) + len(new)

    diff_bytes = 0
    for i in range(len(out)):
        if out[i] != base_bytes[i]:
            if i not in touched:
                raise RuntimeError(f"{tag}: stray modified byte at fo={hex(i)}")
            diff_bytes += 1

    final_bytes = bytes(out)
    return final_bytes, {
        "patch_count": len(patches),
        "layer_counts": layer_counts,
        "total_spec_bytes": sum(layer_bytes.values()),
        "diff_bytes": diff_bytes,
        "overlaps": 0,
        "stray_bytes": 0,
        "bytes": len(final_bytes),
        "sha256": sha256_bytes(final_bytes),
    }


def _uxc_first_id(data: bytes, count: int, base: int) -> int:
    block_shift = struct.unpack_from("<H", data, 10)[0]
    if block_shift != 0:
        return 0x1E000000 + (block_shift << 13)
    for idx in range(count):
        w = struct.unpack_from("<H", data, 16 + 2 * idx)[0]
        if w != 0xFFFF:
            return struct.unpack_from("<I", data, base + 4 * w)[0] - idx
    return 0x1E000000


def parse_uxc(data: bytes) -> dict[int, str]:
    if len(data) < 16 or data[:4] not in (b"uxc\x07", b"UXC\x00"):
        raise RuntimeError("Invalid UXC header magic")
    h3 = struct.unpack_from("<I", data, 12)[0]
    count = h3 & 0x1FFF
    base = 16 + ((h3 >> 11) & 0x7FFC)
    if not (0 < count <= 0x2000 and base == ((16 + 2 * count + 3) & ~3)):
        raise RuntimeError(f"Invalid UXC h3={hex(h3)} count={count} base={base}")
    first = _uxc_first_id(data, count, base)
    out: dict[int, str] = {}
    for idx in range(count):
        w = struct.unpack_from("<H", data, 16 + 2 * idx)[0]
        if w == 0xFFFF:
            continue
        start = base + 4 * w
        end = data.find(b"\x00", start + 4)
        if end < start + 4:
            raise RuntimeError(f"Unterminated UXC string at idx={idx}")
        stored_id = struct.unpack_from("<I", data, start)[0]
        if stored_id != first + idx:
            raise RuntimeError(f"UXC ID mismatch: {hex(stored_id)} != {hex(first + idx)}")
        out[stored_id - 0x1C000000] = data[start + 4:end].decode("utf-8")
    return out


def append_uxc_strings(data: bytes, additions: dict[int, str]) -> bytes:
    if len(data) < 16 or data[:4] not in (b"uxc\x07", b"UXC\x00"):
        raise RuntimeError("Invalid UXC header magic")
    hdr_b0_12 = data[:12]
    h3 = struct.unpack_from("<I", data, 12)[0]
    count = h3 & 0x1FFF
    base = 16 + ((h3 >> 11) & 0x7FFC)
    if not (0 < count <= 0x2000 and base == ((16 + 2 * count + 3) & ~3)):
        raise RuntimeError(f"Invalid UXC h3={hex(h3)}")
    first = _uxc_first_id(data, count, base)
    records: dict[int, bytes] = {}
    for idx in range(count):
        w = struct.unpack_from("<H", data, 16 + 2 * idx)[0]
        if w == 0xFFFF:
            continue
        start = base + 4 * w
        end = data.find(b"\x00", start + 4)
        if end < start + 4:
            raise RuntimeError(f"Unterminated UXC string at idx={idx}")
        stored_id = struct.unpack_from("<I", data, start)[0]
        if stored_id != first + idx:
            raise RuntimeError(f"UXC ID mismatch at idx={idx}")
        records[idx] = data[start + 4:end]

    max_idx = count - 1
    for sid, text in sorted(additions.items()):
        idx = (sid + 0x1C000000) - first
        if not (0 <= idx < 0x2000) or idx in records:
            raise RuntimeError(f"UXC addition collision or out of range: {hex(sid)} (idx={idx})")
        records[idx] = text.encode("utf-8")
        if idx > max_idx:
            max_idx = idx

    new_count = max_idx + 1
    new_base = (16 + 2 * new_count + 3) & ~3
    new_h3 = ((new_base - 16) << 11) | new_count
    if (new_h3 & 0x1FFF) != new_count or (16 + ((new_h3 >> 11) & 0x7FFC)) != new_base:
        raise RuntimeError(f"Computed invalid UXC h3={hex(new_h3)}")

    index_tbl = [0xFFFF] * new_count
    payload = bytearray()
    for idx in sorted(records):
        word_off = len(payload) >> 2
        if word_off >= 0xFFFF:
            raise RuntimeError("UXC payload exceeded 16-bit word offset")
        index_tbl[idx] = word_off
        rec = struct.pack("<I", first + idx) + records[idx] + b"\x00"
        rec += bytes((-len(rec)) & 3)
        payload.extend(rec)

    out = bytearray(hdr_b0_12)
    out.extend(struct.pack("<I", new_h3))
    for w in index_tbl:
        out.extend(struct.pack("<H", w))
    out.extend(bytes(new_base - len(out)))
    out.extend(payload)
    return bytes(out)


def patch_uxc_directory(
    stock_uxc_dir: Path,
    uxc_spec: dict[str, Any],
    out_uxc_dir: Path,
    *,
    strict_sha: bool,
) -> dict[str, Any]:
    out_uxc_dir.mkdir(parents=True, exist_ok=True)
    expected_banks: dict[str, dict[str, Any]] = uxc_spec["expected_34_banks"]
    entries_raw: dict[str, dict[str, str]] = uxc_spec["entries"]
    entries = {int(rid, 0): tr for rid, tr in entries_raw.items()}

    results: dict[str, Any] = {}
    for name, exp_info in sorted(expected_banks.items()):
        src = stock_uxc_dir / name
        if not src.is_file():
            raise FileNotFoundError(f"Missing stock UXC bank: {src}")
        stock_bytes = src.read_bytes()
        if strict_sha and sha256_bytes(stock_bytes) != exp_info["stock_sha256"]:
            raise RuntimeError(
                f"Stock UXC SHA-256 mismatch for {name}: "
                f"{sha256_bytes(stock_bytes)} != {exp_info['stock_sha256']}"
            )
        stock_parsed = parse_uxc(stock_bytes)
        lang = exp_info["lang"]
        additions = {sid: tr.get(lang, tr["en"]) for sid, tr in entries.items()}
        patched = append_uxc_strings(stock_bytes, additions)
        parsed = parse_uxc(patched)

        for sid, txt in stock_parsed.items():
            if parsed.get(sid) != txt:
                raise RuntimeError(f"Stock UXC entry corrupted in {name} @ {hex(sid)}")
        for sid, txt in additions.items():
            if parsed.get(sid) != txt:
                raise RuntimeError(f"Added UXC entry mismatch in {name} @ {hex(sid)}")

        h3 = struct.unpack_from("<I", patched, 12)[0]
        count = h3 & 0x1FFF
        expected_h3 = (((count + 1) // 2) << 13) | count
        if h3 != expected_h3:
            raise RuntimeError(f"Bad libObj h3 in {name}: {hex(h3)} != {hex(expected_h3)}")

        got_sha = sha256_bytes(patched)
        if strict_sha and got_sha != exp_info["merged_sha256"]:
            raise RuntimeError(f"Merged UXC SHA-256 mismatch for {name}: {got_sha} != {exp_info['merged_sha256']}")

        (out_uxc_dir / name).write_bytes(patched)
        results[name] = {"sha256": got_sha, "bytes": len(patched), "count": count, "h3": hex(h3)}

    return {"bank_count": len(results), "added_ids": len(entries), "banks": results}


def check_input_sha(path: Path, expected: str, strict: bool, label: str) -> bytes:
    if not path.is_file():
        raise FileNotFoundError(f"Missing input file ({label}): {path}")
    data = path.read_bytes()
    got = sha256_bytes(data)
    if strict and got != expected:
        raise RuntimeError(f"Input SHA-256 mismatch for {label} ({path}): {got} != {expected}")
    return data


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--unified", action="store_true", help="Apply Cine EI + ER C1 + ER M20 + ER M18 (default)")
    mode.add_argument("--cineei-only", action="store_true", help="Apply Phase 10 Cine EI only onto Latest XC 60489debb")
    ap.add_argument("--xc-appfw", type=Path, required=True, help="Path to Latest XC (60489debb) appFw.so")
    ap.add_argument("--xc-cpapp", type=Path, required=True, help="Path to Latest XC (60489debb) CPAPP-B.BIN")
    ap.add_argument("--xc-libmpr", type=Path, help="Path to Latest XC (60489debb) libmpr.so (required for --unified)")
    ap.add_argument("--stock-libobj", type=Path, help="Path to Sony 6.02 stock libObj.so (required for --unified)")
    ap.add_argument("--stock-uxc-dir", type=Path, help="Directory containing 34 stock string_*.uxc files (optional for --unified)")
    ap.add_argument("--out-dir", type=Path, required=True, help="Output directory for patched binaries")
    ap.add_argument("--allow-unverified-base", action="store_true", help="Skip strict base/output SHA-256 pinning (still checks per-patch expected_hex)")
    args = ap.parse_args()

    cineei_only = bool(args.cineei_only)
    strict = not args.allow_unverified_base

    cineei_manifest = json.loads((PATCHES_DIR / "cineei/manifest.json").read_text(encoding="utf-8"))
    cineei_ap_spec = json.loads((PATCHES_DIR / "cineei/ap_cineei_patches.json").read_text(encoding="utf-8"))
    cineei_cp_spec = json.loads((PATCHES_DIR / "cineei/cp_cineei_patches.json").read_text(encoding="utf-8"))
    unified_manifest = json.loads((PATCHES_DIR / "er_compat/manifest.json").read_text(encoding="utf-8"))

    args.out_dir.mkdir(parents=True, exist_ok=True)
    xc_ap = check_input_sha(args.xc_appfw, cineei_manifest["base_upstream"]["appFw_so_sha256"], strict, "xc_appFw.so")
    xc_cp = check_input_sha(args.xc_cpapp, cineei_manifest["base_upstream"]["CPAPP_B_BIN_sha256"], strict, "xc_CPAPP-B.BIN")

    if cineei_only:
        ap_out, ap_info = apply_patch_list(xc_ap, cineei_ap_spec["patches"], tag="appFw.cineei.so")
        cp_out, cp_info = apply_patch_list(xc_cp, cineei_cp_spec["patches"], tag="CPAPP-B.cineei.BIN")
        if strict:
            assert ap_info["sha256"] == cineei_ap_spec["expected_output_sha256"], f"AP output SHA mismatch: {ap_info['sha256']}"
            assert cp_info["sha256"] == cineei_cp_spec["expected_output_sha256"], f"CP output SHA mismatch: {cp_info['sha256']}"
        (args.out_dir / "appFw.cineei.so").write_bytes(ap_out)
        (args.out_dir / "CPAPP-B.cineei.BIN").write_bytes(cp_out)
        print("CINE EI-ONLY PATCH APPLY: PASS (0 overlaps, 0 stray bytes)")
        print(f"  appFw.cineei.so    : {ap_info['patch_count']} patches, sha256={ap_info['sha256']}")
        print(f"  CPAPP-B.cineei.BIN : {cp_info['patch_count']} patches, sha256={cp_info['sha256']}")
        return 0

    if not args.xc_libmpr or not args.stock_libobj:
        ap.error("--unified requires --xc-libmpr and --stock-libobj (or pass --cineei-only)")

    c1_spec = json.loads((PATCHES_DIR / "er_compat/c1_patches.json").read_text(encoding="utf-8"))
    m20_spec = json.loads((PATCHES_DIR / "er_compat/m20_patches.json").read_text(encoding="utf-8"))
    m18_spec = json.loads((PATCHES_DIR / "er_compat/m18_patches.json").read_text(encoding="utf-8"))
    libobj_spec = json.loads((PATCHES_DIR / "er_compat/m18_libobj_patches.json").read_text(encoding="utf-8"))

    xc_mpr = check_input_sha(args.xc_libmpr, unified_manifest["expected_inputs_sha256"]["xc_libmpr.so"], strict, "xc_libmpr.so")
    stock_obj = check_input_sha(args.stock_libobj, libobj_spec["expected_base_sha256"], strict, "stock_libObj.so")

    ap_patches = (
        cineei_ap_spec["patches"]
        + c1_spec["ap_patches"]
        + m20_spec["shared_ap_ph1_memsz_patches"]
        + m20_spec["ap_patches"]
        + m18_spec["ap_patches"]
    )
    cp_patches = (
        cineei_cp_spec["patches"]
        + c1_spec["cp_patches"]
        + m20_spec["shared_cp_ext2_loader_patches"]
        + m20_spec["cp_patches"]
        + m18_spec["cp_patches"]
    )
    mpr_patches = c1_spec["libmpr_patches"]
    obj_patches = libobj_spec["patches"]

    ap_out, ap_info = apply_patch_list(xc_ap, ap_patches, tag="appFw.merged.so")
    cp_out, cp_info = apply_patch_list(xc_cp, cp_patches, tag="CPAPP-B.merged.BIN")
    mpr_out, mpr_info = apply_patch_list(xc_mpr, mpr_patches, tag="libmpr.merged.so")
    obj_out, obj_info = apply_patch_list(stock_obj, obj_patches, tag="libObj.merged.so")

    exp_out = unified_manifest["expected_unified_outputs_sha256"]
    if strict:
        assert ap_info["sha256"] == exp_out["appFw.merged.so"]["sha256"], f"appFw mismatch: {ap_info['sha256']}"
        assert cp_info["sha256"] == exp_out["CPAPP-B.merged.BIN"]["sha256"], f"CPAPP-B mismatch: {cp_info['sha256']}"
        assert mpr_info["sha256"] == exp_out["libmpr.merged.so"]["sha256"], f"libmpr mismatch: {mpr_info['sha256']}"
        assert obj_info["sha256"] == exp_out["libObj.merged.so"]["sha256"], f"libObj mismatch: {obj_info['sha256']}"

    (args.out_dir / "appFw.merged.so").write_bytes(ap_out)
    (args.out_dir / "CPAPP-B.merged.BIN").write_bytes(cp_out)
    (args.out_dir / "libmpr.merged.so").write_bytes(mpr_out)
    (args.out_dir / "libObj.merged.so").write_bytes(obj_out)

    uxc_summary = None
    if args.stock_uxc_dir:
        uxc_spec = json.loads((PATCHES_DIR / "er_compat/uxc_additions.json").read_text(encoding="utf-8"))
        uxc_summary = patch_uxc_directory(args.stock_uxc_dir, uxc_spec, args.out_dir / "uxc", strict_sha=strict)

    print("UNIFIED PATCH APPLY: PASS (0 overlaps, 0 stray bytes)")
    print(f"  appFw.merged.so    : {ap_info['patch_count']} patches ({ap_info['diff_bytes']} diff B), sha256={ap_info['sha256']}")
    print(f"  CPAPP-B.merged.BIN : {cp_info['patch_count']} patches ({cp_info['diff_bytes']} diff B), sha256={cp_info['sha256']}")
    print(f"  libmpr.merged.so   : {mpr_info['patch_count']} patches ({mpr_info['diff_bytes']} diff B), sha256={mpr_info['sha256']}")
    print(f"  libObj.merged.so   : {obj_info['patch_count']} patches ({obj_info['diff_bytes']} diff B), sha256={obj_info['sha256']}")
    if uxc_summary:
        print(f"  uxc/               : {uxc_summary['bank_count']}/34 banks (+{uxc_summary['added_ids']} IDs, h3=0x008c88c8, round-trip verified)")
    else:
        print("  uxc/               : skipped (pass --stock-uxc-dir <dir> to generate 34 merged UXC banks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
