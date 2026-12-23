#!/usr/bin/env python3
"""Standalone offline Sony ILCE-7M4 (6.02) BODYDATA.DAT decoder, repacker,
RSA-2048 signer, and 15/15 round-trip verifier.

Pure Python 3 standard library + system CLI tools (openssl, debugfs, e2fsck, mcopy).
Optional numpy acceleration is used automatically if installed, with a pure-Python
fallback when numpy is absent (zero pip dependencies required).

UFU/FDAT container framing constants and decoding logic follow the publicly
documented CXD90057 format and MIT-licensed reference from
Erlla/sony-a7m4-custom-firmware@0332a1fa (see tools/repack/THIRD_PARTY_NOTICES.md).
"""
from __future__ import annotations

import array
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zlib
from pathlib import Path
from typing import Any

OFFICIAL_DAT_SHA256 = "ad6df47a0a93a46336b9920a0d8891d0c766f8c96fa68ebda8685f6c21621188"
OFFICIAL_DAT_SIZE = 757_480_856
OFFICIAL_PLAIN_SHA256 = "4fd810b8d20ea239e0df01aded90687baef1ca2c8df208a7f58c4989f85799c3"
OFFICIAL_PLAIN_SIZE = 754_521_088

UFU_MAGIC = b"\x89UFU\r\n\x1a\n"
HEADER_SIZE = 512
SIGNATURE_SIZE = 256
# Publicly researched CXD90057 container-format constants (NOT signing keys).
KEY_HEADER_HEX = "e3b0c44298fc1c149afbf4c8996fb924"
KEY_K8_HEX = "434589432d319010f1132727353286ce4d7ede8b9c4f7217a0e0226e0f0edc69"

EXTRA_TOOL_DIRS = (
    "/opt/homebrew/opt/e2fsprogs/sbin",
    "/opt/homebrew/sbin",
    "/opt/homebrew/bin",
    "/usr/local/opt/e2fsprogs/sbin",
    "/usr/local/sbin",
    "/usr/local/bin",
    "/usr/sbin",
    "/sbin",
)


def find_tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for d in EXTRA_TOOL_DIRS:
        p = Path(d) / name
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def require_tool(name: str) -> str:
    p = find_tool(name)
    if not p:
        raise RuntimeError(f"Required system tool not found: {name}")
    return p


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str], *, input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, input=input_bytes, capture_output=True)
    if res.returncode != 0:
        out_s = res.stdout.decode("utf-8", "replace")
        err_s = res.stderr.decode("utf-8", "replace")
        raise RuntimeError(f"Command failed ({res.returncode}): {cmd}\nSTDOUT:\n{out_s}\nSTDERR:\n{err_s}")
    return res


def ufu_layout(path: Path) -> tuple[int, int, int]:
    """Parse UFU container and return (fdat_start, sig_offset, dend_offset)."""
    total = path.stat().st_size
    chunks: list[tuple[bytes, int, int]] = []
    with path.open("rb") as f:
        if f.read(8) != UFU_MAGIC:
            raise RuntimeError(f"Invalid UFU magic in {path}")
        pos = 8
        while pos < total:
            f.seek(pos)
            hdr = f.read(8)
            if len(hdr) != 8:
                raise RuntimeError("Truncated UFU chunk header")
            sz, tag = struct.unpack(">I4s", hdr)
            if pos + 8 + sz > total:
                raise RuntimeError("UFU chunk exceeds file boundary")
            chunks.append((tag, pos + 8, sz))
            pos += 8 + sz
    if len(chunks) < 2 or chunks[-1][0] != b"DEND" or chunks[-1][2] != 4:
        raise RuntimeError("Missing final DEND CRC chunk")
    fdat = [c for c in chunks if c[0] == b"FDAT"]
    if len(fdat) != 1 or chunks[-2] != fdat[0] or fdat[0][2] < HEADER_SIZE + 16 + SIGNATURE_SIZE:
        raise RuntimeError("Unexpected FDAT chunk layout")
    if sum(1 for c in chunks if c[0] == b"DEND") != 1:
        raise RuntimeError("Duplicate DEND chunk")
    _, start, sz = fdat[0]
    return start, start + sz - SIGNATURE_SIZE, total - 12


def prefix_crc(path: Path, end: int) -> int:
    crc = 0
    with path.open("rb") as f:
        rem = end
        while rem > 0:
            chunk = f.read(min(4 << 20, rem))
            if not chunk:
                raise RuntimeError("Unexpected EOF while computing DEND CRC32")
            crc = zlib.crc32(chunk, crc)
            rem -= len(chunk)
    return crc & 0xFFFFFFFF


def verify_plain_header(hdr: bytes, total_size: int) -> tuple[int, int, str]:
    if len(hdr) != HEADER_SIZE or hdr[:8] != b"UDTRFIRM":
        raise RuntimeError("Invalid UDTRFIRM header")
    stored_crc = struct.unpack_from("<I", hdr, 8)[0]
    calc_crc = zlib.crc32(hdr[12:]) & 0xFFFFFFFF
    if stored_crc != calc_crc:
        raise RuntimeError(f"UDTRFIRM header CRC mismatch: {hex(stored_crc)} != {hex(calc_crc)}")
    bcd_min, maj = hdr[0x20], hdr[0x21]
    if (bcd_min & 0xF) > 9 or (bcd_min >> 4) > 9 or maj > 9:
        raise RuntimeError("Invalid BCD version in UDTRFIRM header")
    ver = f"{maj}.{bcd_min >> 4}{bcd_min & 0xF}"
    offset, length, number = struct.unpack_from("<III", hdr, 48)
    if not (512 <= offset <= offset + length <= total_size and number <= 28):
        raise RuntimeError("Invalid firmware region bounds in UDTRFIRM header")
    for idx in range(number):
        _, off, cnt, _ = struct.unpack_from("<4sIII", hdr, 64 + 16 * idx)
        if off + cnt > total_size:
            raise RuntimeError("Filesystem region outside plaintext FDAT")
    return offset, length, ver


def _aes_crypt_stream(
    openssl_bin: str,
    cipher: str,
    key_hex: str,
    iv_hex: str | None,
    in_path: Path,
    out_path: Path,
    *,
    decrypt: bool,
) -> None:
    cmd = [openssl_bin, "enc", f"-{cipher}", "-nopad", "-K", key_hex]
    if iv_hex is not None:
        cmd += ["-iv", iv_hex]
    cmd += ["-d" if decrypt else "-e", "-in", str(in_path), "-out", str(out_path)]
    run_cmd(cmd)


def _unpack_blocks_to_plain(raw_blocks_path: Path, plain_out: Path) -> tuple[int, str, str]:
    """Validate 1024-byte UFU block checksums and extract contiguous plaintext FDAT."""
    try:
        import numpy as np  # type: ignore
    except ImportError:
        np = None

    total_raw = raw_blocks_path.stat().st_size
    if total_raw <= 0 or total_raw % 1024 != 0:
        raise RuntimeError("Invalid decrypted FDAT block stream length")
    total_blocks = total_raw // 1024
    hasher = hashlib.sha256()
    header = bytearray()
    total_plain = 0

    with raw_blocks_path.open("rb") as src, plain_out.open("wb") as dst:
        for base in range(0, total_blocks, 4096):
            num = min(4096, total_blocks - base)
            buf = src.read(num * 1024)
            if len(buf) != num * 1024:
                raise RuntimeError("Short read from decrypted block stream")
            full = num - 1 if (base + num == total_blocks) else num

            if np is not None:
                arr = np.frombuffer(buf, dtype=np.uint8).reshape(num, 1024)
                words = arr.view("<u2").reshape(num, 512)
                flags = words[:, 1]
                sizes = flags & 0x7FFF
                if full and not bool(np.all(sizes[:full] == 1020) and np.all(flags[:full] < 0x8000)):
                    raise RuntimeError("UFU non-final block layout mismatch")
                if full != num:
                    if not (int(flags[-1]) & 0x8000 and 0 < int(sizes[-1]) <= 1020):
                        raise RuntimeError("UFU invalid final block")
                if not bool(np.all((words[:, 1:].sum(axis=1, dtype=np.uint64) & 0xFFFF) == words[:, 0])):
                    raise RuntimeError("UFU block checksum mismatch")
                payload = arr[:full, 4:].tobytes()
                if full != num:
                    payload += arr[-1, 4:4 + int(sizes[-1])].tobytes()
            else:
                out_parts: list[bytes] = []
                words_all = array.array("H")
                words_all.frombytes(buf)
                if sys.byteorder != "little":
                    words_all.byteswap()
                for i in range(num):
                    w0 = i * 512
                    cksum = words_all[w0]
                    flag = words_all[w0 + 1]
                    sz = flag & 0x7FFF
                    is_last = (base + i == total_blocks - 1)
                    if not is_last:
                        if sz != 1020 or (flag & 0x8000):
                            raise RuntimeError("UFU non-final block layout mismatch")
                    else:
                        if not (flag & 0x8000) or not (0 < sz <= 1020):
                            raise RuntimeError("UFU invalid final block")
                    if (sum(words_all[w0 + 1:w0 + 512]) & 0xFFFF) != cksum:
                        raise RuntimeError(f"UFU block checksum mismatch at block {base + i}")
                    boff = i * 1024 + 4
                    out_parts.append(buf[boff:boff + sz])
                payload = b"".join(out_parts)

            dst.write(payload)
            hasher.update(payload)
            if len(header) < HEADER_SIZE:
                header.extend(payload[:HEADER_SIZE - len(header)])
            total_plain += len(payload)

    _, _, ver = verify_plain_header(bytes(header), total_plain)
    return total_plain, hasher.hexdigest(), ver


def decode_bodydata(dat_path: Path, plain_out: Path, work_dir: Path | None = None) -> dict[str, Any]:
    """Decode BODYDATA.DAT -> plaintext FDAT using openssl + stdlib (optional numpy)."""
    openssl_bin = require_tool("openssl")
    start, sig_off, dend = ufu_layout(dat_path)
    enc_size = sig_off - start - 16
    if enc_size <= 0 or enc_size % 1024 != 0:
        raise RuntimeError("Invalid FDAT encrypted payload length")

    calc_dend_crc = prefix_crc(dat_path, dend)
    with dat_path.open("rb") as f:
        f.seek(dend + 8)
        stored_dend_crc = struct.unpack(">I", f.read(4))[0]
        if stored_dend_crc != calc_dend_crc:
            raise RuntimeError(f"DEND CRC32 mismatch: {hex(stored_dend_crc)} != {hex(calc_dend_crc)}")
        f.seek(sig_off - 16)
        iv = f.read(16)

    with tempfile.TemporaryDirectory(prefix="ufu_dec_", dir=str(work_dir) if work_dir else None) as td:
        tmp = Path(td)
        ct_ecb = tmp / "ct_ecb.bin"
        ct_cbc = tmp / "ct_cbc.bin"
        pt_ecb = tmp / "pt_ecb.bin"
        pt_cbc = tmp / "pt_cbc.bin"
        raw_blocks = tmp / "raw_blocks.bin"

        with dat_path.open("rb") as f:
            f.seek(start)
            ct_ecb.write_bytes(f.read(512))
            rem = enc_size - 512
            with ct_cbc.open("wb") as out:
                while rem > 0:
                    c = f.read(min(4 << 20, rem))
                    if not c:
                        raise RuntimeError("Truncated FDAT ciphertext")
                    out.write(c)
                    rem -= len(c)

        _aes_crypt_stream(openssl_bin, "aes-128-ecb", KEY_HEADER_HEX, None, ct_ecb, pt_ecb, decrypt=True)
        _aes_crypt_stream(openssl_bin, "aes-256-cbc", KEY_K8_HEX, iv.hex(), ct_cbc, pt_cbc, decrypt=True)
        ct_ecb.unlink()
        ct_cbc.unlink()

        with raw_blocks.open("wb") as out:
            out.write(pt_ecb.read_bytes())
            with pt_cbc.open("rb") as f:
                shutil.copyfileobj(f, out, 4 << 20)
        pt_ecb.unlink()
        pt_cbc.unlink()

        plain_out.parent.mkdir(parents=True, exist_ok=True)
        total_plain, plain_sha, ver = _unpack_blocks_to_plain(raw_blocks, plain_out)

    return {
        "plaintext_bytes": total_plain,
        "plaintext_sha256": plain_sha,
        "declared_version": ver,
        "dend_crc32": f"{calc_dend_crc:08x}",
    }


def encode_and_sign_bodydata(
    template_dat: Path,
    plain_fdat: Path,
    private_key_pem: Path,
    out_dat: Path,
    *,
    declare_version: str = "6.03",
    work_dir: Path | None = None,
) -> dict[str, Any]:
    """Encode plaintext FDAT into template UFU framing, rewrite BCD version header,
    encrypt via openssl, RSA-2048 SHA-256 sign, and finalize outer DEND CRC32."""
    try:
        import numpy as np  # type: ignore
    except ImportError:
        np = None

    openssl_bin = require_tool("openssl")
    parts = declare_version.split(".")
    if len(parts) != 2 or not (parts[0].isdigit() and parts[1].isdigit()):
        raise RuntimeError(f"Invalid --declare-version '{declare_version}' (expected X.YY)")
    maj, minor = int(parts[0]), int(parts[1])
    if not (0 <= maj <= 9 and 0 <= minor <= 99):
        raise RuntimeError(f"Version out of range: {declare_version}")

    start, sig_off, dend = ufu_layout(template_dat)
    enc_size = sig_off - start - 16
    total_blocks = enc_size // 1024

    with template_dat.open("rb") as f:
        prefix = f.read(start)
        f.seek(sig_off - 16)
        iv = f.read(16)

    with tempfile.TemporaryDirectory(prefix="ufu_enc_", dir=str(work_dir) if work_dir else None) as td:
        tmp = Path(td)
        # 1. Decrypt template blocks once so we preserve exact final-block padding bytes
        tmpl_ct_ecb = tmp / "t_ct_ecb.bin"
        tmpl_ct_cbc = tmp / "t_ct_cbc.bin"
        tmpl_pt_ecb = tmp / "t_pt_ecb.bin"
        tmpl_pt_cbc = tmp / "t_pt_cbc.bin"
        tmpl_raw = tmp / "t_raw.bin"
        with template_dat.open("rb") as f:
            f.seek(start)
            tmpl_ct_ecb.write_bytes(f.read(512))
            rem = enc_size - 512
            with tmpl_ct_cbc.open("wb") as out:
                while rem > 0:
                    c = f.read(min(4 << 20, rem))
                    out.write(c)
                    rem -= len(c)
        _aes_crypt_stream(openssl_bin, "aes-128-ecb", KEY_HEADER_HEX, None, tmpl_ct_ecb, tmpl_pt_ecb, decrypt=True)
        _aes_crypt_stream(openssl_bin, "aes-256-cbc", KEY_K8_HEX, iv.hex(), tmpl_ct_cbc, tmpl_pt_cbc, decrypt=True)
        tmpl_ct_ecb.unlink()
        tmpl_ct_cbc.unlink()
        with tmpl_raw.open("wb") as out:
            out.write(tmpl_pt_ecb.read_bytes())
            with tmpl_pt_cbc.open("rb") as f:
                shutil.copyfileobj(f, out, 4 << 20)
        tmpl_pt_ecb.unlink()
        tmpl_pt_cbc.unlink()

        # 2. Rewrite plaintext UDTRFIRM header BCD version + CRC32 in memory for block 0
        plain_hdr = bytearray()
        with plain_fdat.open("rb") as pf:
            plain_hdr.extend(pf.read(HEADER_SIZE))
        if len(plain_hdr) != HEADER_SIZE or plain_hdr[:8] != b"UDTRFIRM":
            raise RuntimeError("Input plaintext FDAT has invalid UDTRFIRM header")
        plain_hdr[0x20] = ((minor // 10) << 4) | (minor % 10)
        plain_hdr[0x21] = maj
        struct.pack_into("<I", plain_hdr, 8, zlib.crc32(bytes(plain_hdr[12:HEADER_SIZE])) & 0xFFFFFFFF)
        plain_hdr_bytes = bytes(plain_hdr)

        # 3. Reframe replacement plaintext into 1024-byte blocks preserving template flags/padding
        new_pt_ecb = tmp / "n_pt_ecb.bin"
        new_pt_cbc = tmp / "n_pt_cbc.bin"
        plain_pos = 0

        def read_replacement(n_bytes: int, pf) -> bytes:
            nonlocal plain_pos
            if plain_pos < HEADER_SIZE:
                take_hdr = min(HEADER_SIZE - plain_pos, n_bytes)
                chunk = plain_hdr_bytes[plain_pos:plain_pos + take_hdr]
                plain_pos += take_hdr
                rem_n = n_bytes - take_hdr
                if rem_n > 0:
                    rest = pf.read(rem_n)
                    if len(rest) != rem_n:
                        raise RuntimeError("Replacement plaintext FDAT truncated")
                    plain_pos += rem_n
                    return chunk + rest
                return chunk
            data = pf.read(n_bytes)
            if len(data) != n_bytes:
                raise RuntimeError("Replacement plaintext FDAT truncated")
            plain_pos += n_bytes
            return data

        with tmpl_raw.open("rb") as tf, plain_fdat.open("rb") as pf, new_pt_cbc.open("wb") as cbc_out:
            pf.seek(HEADER_SIZE)
            for base in range(0, total_blocks, 4096):
                num = min(4096, total_blocks - base)
                orig = tf.read(num * 1024)
                full = num - 1 if (base + num == total_blocks) else num

                if np is not None:
                    arr = np.frombuffer(orig, dtype=np.uint8).reshape(num, 1024).copy()
                    words = arr.view("<u2").reshape(num, 512)
                    last_sz = int(words[-1, 1] & 0x7FFF) if full != num else 0
                    need = full * 1020 + last_sz
                    rep = read_replacement(need, pf)
                    if full:
                        arr[:full, 4:] = np.frombuffer(rep[:full * 1020], dtype=np.uint8).reshape(full, 1020)
                    if full != num:
                        arr[-1, 4:4 + last_sz] = np.frombuffer(rep[full * 1020:], dtype=np.uint8)
                    words[:, 0] = words[:, 1:].sum(axis=1, dtype=np.uint64) & 0xFFFF
                    raw_out = arr.tobytes()
                else:
                    out_buf = bytearray(orig)
                    for i in range(num):
                        boff = i * 1024
                        flag = struct.unpack_from("<H", out_buf, boff + 2)[0]
                        sz = flag & 0x7FFF
                        rep = read_replacement(sz, pf)
                        out_buf[boff + 4:boff + 4 + sz] = rep
                        w = array.array("H")
                        w.frombytes(out_buf[boff + 2:boff + 1024])
                        if sys.byteorder != "little":
                            w.byteswap()
                        struct.pack_into("<H", out_buf, boff, sum(w) & 0xFFFF)
                    raw_out = bytes(out_buf)

                if base == 0:
                    new_pt_ecb.write_bytes(raw_out[:512])
                    cbc_out.write(raw_out[512:])
                else:
                    cbc_out.write(raw_out)
            if pf.read(1):
                raise RuntimeError("Replacement plaintext FDAT longer than template")
        tmpl_raw.unlink()

        # 4. Encrypt ECB (512 B) + CBC (rest)
        new_ct_ecb = tmp / "n_ct_ecb.bin"
        new_ct_cbc = tmp / "n_ct_cbc.bin"
        _aes_crypt_stream(openssl_bin, "aes-128-ecb", KEY_HEADER_HEX, None, new_pt_ecb, new_ct_ecb, decrypt=False)
        _aes_crypt_stream(openssl_bin, "aes-256-cbc", KEY_K8_HEX, iv.hex(), new_pt_cbc, new_ct_cbc, decrypt=False)
        new_pt_ecb.unlink()
        new_pt_cbc.unlink()

        # 5. Assemble signed-region file (ciphertext + IV) & sign via openssl dgst -sha256 -sign
        signed_region = tmp / "signed_region.bin"
        with signed_region.open("wb") as out:
            out.write(new_ct_ecb.read_bytes())
            with new_ct_cbc.open("rb") as f:
                shutil.copyfileobj(f, out, 4 << 20)
            out.write(iv)
        new_ct_ecb.unlink()
        new_ct_cbc.unlink()

        sig_file = tmp / "fdat.sig"
        run_cmd([openssl_bin, "dgst", "-sha256", "-sign", str(private_key_pem), "-out", str(sig_file), str(signed_region)])
        sig_bytes = sig_file.read_bytes()
        if len(sig_bytes) != SIGNATURE_SIZE:
            raise RuntimeError(f"Expected 256-byte RSA-2048 signature, got {len(sig_bytes)} B")

        # 6. Write final BODYDATA.DAT with outer DEND CRC32
        out_dat.parent.mkdir(parents=True, exist_ok=True)
        crc = zlib.crc32(prefix)
        with out_dat.open("wb") as dst:
            dst.write(prefix)
            with signed_region.open("rb") as sf:
                while chunk := sf.read(4 << 20):
                    dst.write(chunk)
                    crc = zlib.crc32(chunk, crc)
            dst.write(sig_bytes)
            crc = zlib.crc32(sig_bytes, crc) & 0xFFFFFFFF
            dst.write(struct.pack(">I4sI", 4, b"DEND", crc))
        signed_region.unlink()

    if out_dat.stat().st_size != template_dat.stat().st_size:
        raise RuntimeError("Output BODYDATA.DAT size differs from official template")
    return {
        "output_path": str(out_dat),
        "output_bytes": out_dat.stat().st_size,
        "output_sha256": sha256_file(out_dat),
        "declared_version": declare_version,
        "dend_crc32": f"{crc:08x}",
    }


def tar_index(plain_fdat: Path) -> dict[str, tuple[int, int]]:
    with plain_fdat.open("rb") as f:
        offset, length, _ = verify_plain_header(f.read(HEADER_SIZE), plain_fdat.stat().st_size)
        f.seek(offset)
        result: dict[str, tuple[int, int]] = {}
        with tarfile.open(fileobj=f, mode="r|") as archive:
            for member in archive:
                name = member.name.removeprefix("./")
                if name in result or name.startswith("/") or ".." in Path(name).parts:
                    raise RuntimeError(f"Invalid TAR member: {name}")
                if member.isfile():
                    if member.offset_data + member.size > length:
                        raise RuntimeError(f"TAR member outside firmware bounds: {name}")
                    result[name] = (offset + member.offset_data, member.size)
        return result


def extract_tar_member(plain_fdat: Path, index: dict[str, tuple[int, int]], name: str, dst: Path) -> None:
    off, sz = index[name]
    dst.parent.mkdir(parents=True, exist_ok=True)
    with plain_fdat.open("rb") as f, dst.open("wb") as out:
        f.seek(off)
        rem = sz
        while rem > 0:
            c = f.read(min(4 << 20, rem))
            if not c:
                raise RuntimeError(f"Truncated TAR member {name}")
            out.write(c)
            rem -= len(c)


def update_part_image_sum(content: bytes, changes: dict[str, tuple[bytes, bytes]]) -> bytes:
    lines = content.decode("ascii").splitlines(keepends=True)
    matched: set[str] = set()
    for idx, line in enumerate(lines):
        fields = line.split(",")
        if len(fields) <= 10 or fields[10] not in changes:
            continue
        name = fields[10]
        old_b, new_b = changes[name]
        if (name in matched or len(fields[1]) != 8
                or int(fields[1], 16) != (zlib.crc32(old_b) & 0xFFFFFFFF)
                or int(fields[2], 16) != len(old_b) or len(old_b) != len(new_b)):
            raise RuntimeError(f"Unexpected part_image.sum row for {name}")
        fields[1] = f"{zlib.crc32(new_b) & 0xFFFFFFFF:08x}"
        lines[idx] = ",".join(fields)
        matched.add(name)
    out = "".join(lines).encode("ascii")
    if matched != set(changes) or len(out) != len(content):
        raise RuntimeError("part_image.sum update mismatch")
    return out


def ensure_rsa2048_keypair(private_key: Path | None, out_dir: Path) -> tuple[Path, Path, bool]:
    """Ensure a valid RSA-2048 private key + paired public key exist.
    Returns (private_pem, public_pem, generated_new)."""
    openssl_bin = require_tool("openssl")
    out_dir.mkdir(parents=True, exist_ok=True)
    if private_key is not None:
        if not private_key.is_file():
            raise FileNotFoundError(f"Private key not found: {private_key}")
        pub_out = out_dir / "updater_public.pem"
        run_cmd([openssl_bin, "pkey", "-in", str(private_key), "-pubout", "-out", str(pub_out)])
        return private_key, pub_out, False

    priv_out = out_dir / "my_updater_private.pem"
    pub_out = out_dir / "my_updater_public.pem"
    generated = False
    if not priv_out.is_file():
        run_cmd([openssl_bin, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(priv_out)])
        os.chmod(priv_out, 0o600)
        generated = True
    run_cmd([openssl_bin, "pkey", "-in", str(priv_out), "-pubout", "-out", str(pub_out)])
    return priv_out, pub_out, generated


def pack_and_verify_bodydata(
    *,
    official_dat: Path,
    official_plain_fdat: Path,
    ap_ext2_stock: Path,
    cp_fat12_stock: Path,
    lib_files: list[tuple[Path, str, bool]],  # (local_path, ext2_dst_path, already_exists)
    uxc_dir: Path | None,
    cp_bin_path: Path,
    private_key_pem: Path,
    public_key_pem: Path,
    out_dat: Path,
    declare_version: str,
    work_dir: Path,
) -> dict[str, Any]:
    """Inject patched AP/CP files into ext2/FAT12, pack plaintext FDAT, encrypt & sign
    BODYDATA.DAT, and run full independent 15/15-style round-trip verification!"""
    debugfs_bin = require_tool("debugfs")
    e2fsck_bin = require_tool("e2fsck")
    mcopy_bin = require_tool("mcopy")
    openssl_bin = require_tool("openssl")

    work_dir.mkdir(parents=True, exist_ok=True)
    ap_ext2 = work_dir / "ap-merged.ext2"
    cp_fat12 = work_dir / "cp-merged.fat12"
    merged_fdat = work_dir / "merged.fdat"
    if out_dat.exists():
        out_dat.unlink()

    # 1. Build patched ext2 (nflasha15)
    shutil.copy2(ap_ext2_stock, ap_ext2)
    cmds: list[str] = []
    expected_libs: list[tuple[str, str, str]] = []
    for src_p, dst_path, exists in lib_files:
        if exists:
            cmds.append(f"rm {dst_path}")
        cmds.append(f'write "{src_p}" {dst_path}')
        cmds.append(f"set_inode_field {dst_path} mode 0100555")
        cmds.append(f"set_inode_field {dst_path} uid 57285")
        cmds.append(f"set_inode_field {dst_path} gid 1000")
        expected_libs.append((src_p.name, dst_path, sha256_file(src_p)))

    expected_uxcs: list[tuple[str, str]] = []
    if uxc_dir is not None:
        uxc_files = sorted(uxc_dir.glob("string_*.uxc"))
        if len(uxc_files) != 34:
            raise RuntimeError(f"Expected 34 merged UXC banks in {uxc_dir}, found {len(uxc_files)}")
        for uxc_p in uxc_files:
            dst_path = f"/share/app/{uxc_p.name}"
            cmds.append(f"rm {dst_path}")
            cmds.append(f'write "{uxc_p}" {dst_path}')
            cmds.append(f"set_inode_field {dst_path} mode 0100644")
            cmds.append(f"set_inode_field {dst_path} uid 57285")
            cmds.append(f"set_inode_field {dst_path} gid 1000")
            expected_uxcs.append((uxc_p.name, sha256_file(uxc_p)))

    # Symlink /data/lut -> /cert/lut (required for user LUT storage)
    cmds.append("symlink /data/lut /cert/lut")
    cmds.append("set_inode_field /data/lut uid 57285")
    cmds.append("set_inode_field /data/lut gid 1000")

    cmd_file = work_dir / "debugfs_ap.cmd"
    cmd_file.write_text("\n".join(cmds) + "\n", encoding="utf-8")
    run_cmd([debugfs_bin, "-w", "-f", str(cmd_file), str(ap_ext2)])
    run_cmd([e2fsck_bin, "-fn", str(ap_ext2)])
    with ap_ext2.open("rb") as f:
        f.seek(1120)
        incompat = struct.unpack("<I", f.read(4))[0]
    if (incompat & ~0x02) != 0:
        raise RuntimeError(f"Unexpected ext2 incompat flags: {hex(incompat)}")
    if ap_ext2.stat().st_size != ap_ext2_stock.stat().st_size:
        raise RuntimeError("ap-merged.ext2 size changed")

    # 2. Build patched FAT12 (nflasha8)
    expected_cp_sha = sha256_file(cp_bin_path)
    shutil.copy2(cp_fat12_stock, cp_fat12)
    run_cmd([mcopy_bin, "-o", "-i", str(cp_fat12), str(cp_bin_path), "::/CPAPP-B.BIN"])
    if cp_fat12.stat().st_size != cp_fat12_stock.stat().st_size:
        raise RuntimeError("cp-merged.fat12 size changed")

    # 3. Pack plaintext merged.fdat (nflasha15, nflasha8, nflasha5 WBI2->WBI3, part_image.sum)
    shutil.copy2(official_plain_fdat, merged_fdat)
    index = tar_index(merged_fdat)
    changes: dict[str, tuple[bytes, bytes]] = {}
    with merged_fdat.open("r+b") as stream:
        def read_m(name: str) -> bytes:
            off, sz = index[name]
            stream.seek(off)
            data = stream.read(sz)
            if len(data) != sz:
                raise RuntimeError(f"Short read for TAR member {name}")
            return data

        def write_m(name: str, before: bytes, after: bytes) -> None:
            off, sz = index[name]
            if not (len(before) == len(after) == sz):
                raise RuntimeError(f"TAR member size mismatch for {name}")
            stream.seek(off)
            stream.write(after)
            changes[name] = (before, after)

        write_m("0700_part_image/dev/nflasha15", read_m("0700_part_image/dev/nflasha15"), ap_ext2.read_bytes())
        write_m("0700_part_image/dev/nflasha8", read_m("0700_part_image/dev/nflasha8"), cp_fat12.read_bytes())
        old_5 = read_m("0700_part_image/dev/nflasha5")
        if old_5[:4] != b"WBI2":
            raise RuntimeError(f"Unexpected nflasha5 header: {old_5[:4]!r}")
        write_m("0700_part_image/dev/nflasha5", old_5, b"WBI3" + old_5[4:])

        old_sum = read_m("0701_part_image_sum/part_image.sum")
        subset = {k.removeprefix("0700_part_image/"): v for k, v in changes.items()}
        new_sum = update_part_image_sum(old_sum, subset)
        write_m("0701_part_image_sum/part_image.sum", old_sum, new_sum)

    if tar_index(merged_fdat) != index:
        raise RuntimeError("TAR layout changed during FDAT repacking")

    # 4. Encrypt & RSA-2048 sign BODYDATA.DAT
    sign_info = encode_and_sign_bodydata(
        official_dat, merged_fdat, private_key_pem, out_dat,
        declare_version=declare_version, work_dir=work_dir,
    )

    # Free large intermediates before round-trip verification
    for p in (ap_ext2, cp_fat12, merged_fdat):
        p.unlink(missing_ok=True)

    # 5. Independent round-trip verification of out_dat (NEVER trusting build intermediates!)
    checks: list[dict[str, Any]] = []

    def rec(name: str, ok: bool, detail: Any = None) -> None:
        checks.append({"name": name, "passed": bool(ok), "detail": detail})
        status = "PASS" if ok else "FAIL"
        print(f"    [{status}] {name}" + (f" :: {detail}" if detail is not None else ""))
        if not ok:
            raise RuntimeError(f"Round-trip verification failed: {name} :: {detail}")

    with tempfile.TemporaryDirectory(prefix="rt_verify_", dir=str(work_dir)) as td:
        tmp = Path(td)

        # 5a. OpenSSL RSA-2048 SHA-256 signature verification
        start, sig_off, _ = ufu_layout(out_dat)
        ct_p = tmp / "signed_region.bin"
        sig_p = tmp / "fdat.sig"
        with out_dat.open("rb") as f:
            f.seek(start)
            rem = sig_off - start
            with ct_p.open("wb") as out:
                while rem > 0:
                    c = f.read(min(4 << 20, rem))
                    out.write(c)
                    rem -= len(c)
            sig_p.write_bytes(f.read(SIGNATURE_SIZE))
        v_res = run_cmd([openssl_bin, "dgst", "-sha256", "-verify", str(public_key_pem), "-signature", str(sig_p), str(ct_p)])
        v_txt = v_res.stdout.decode("utf-8", "replace").strip()
        rec("rsa2048_sha256_signature_verified", "Verified OK" in v_txt, v_txt)
        ct_p.unlink()

        # 5b. Full decode & UDTRFIRM header / CRC32 / version check
        rt_plain = tmp / "decoded.fdat"
        dec_info = decode_bodydata(out_dat, rt_plain, work_dir=tmp)
        rec("decoded_header_crc_and_version",
            dec_info["declared_version"] == declare_version and dec_info["plaintext_bytes"] == OFFICIAL_PLAIN_SIZE,
            {"version": dec_info["declared_version"], "bytes": dec_info["plaintext_bytes"]})

        # 5c. Exact TAR diff vs official 6.02 plaintext (ONLY 4 expected members)
        idx_new = tar_index(rt_plain)
        idx_old = tar_index(official_plain_fdat)
        rec("tar_index_identical_to_official", idx_new == idx_old, f"{len(idx_new)} members")

        changed_members: list[str] = []
        with official_plain_fdat.open("rb") as fo, rt_plain.open("rb") as fn:
            for name, (off, sz) in idx_new.items():
                fo.seek(off)
                fn.seek(off)
                diff = False
                for pos in range(0, sz, 4 << 20):
                    n = min(4 << 20, sz - pos)
                    if fo.read(n) != fn.read(n):
                        diff = True
                        break
                if diff:
                    changed_members.append(name)
        expected_changed = {
            "0700_part_image/dev/nflasha15",
            "0700_part_image/dev/nflasha8",
            "0700_part_image/dev/nflasha5",
            "0701_part_image_sum/part_image.sum",
        }
        rec("only_4_expected_tar_members_changed", set(changed_members) == expected_changed, sorted(changed_members))

        # 5d. Extract nflasha15, nflasha8, nflasha5, part_image.sum & verify WBI3 + sum
        ext_15 = tmp / "nflasha15.ext2"
        ext_8 = tmp / "nflasha8.fat12"
        ext_5 = tmp / "nflasha5.wbi"
        ext_sum = tmp / "part_image.sum"
        extract_tar_member(rt_plain, idx_new, "0700_part_image/dev/nflasha15", ext_15)
        extract_tar_member(rt_plain, idx_new, "0700_part_image/dev/nflasha8", ext_8)
        extract_tar_member(rt_plain, idx_new, "0700_part_image/dev/nflasha5", ext_5)
        extract_tar_member(rt_plain, idx_new, "0701_part_image_sum/part_image.sum", ext_sum)

        wbi_hdr = ext_5.read_bytes()[:4]
        rec("nflasha5_wbi3_invalidation_marker", wbi_hdr == b"WBI3", repr(wbi_hdr))

        old_sum_p = tmp / "old_sum"
        old_5_p = tmp / "old_5"
        extract_tar_member(official_plain_fdat, idx_old, "0701_part_image_sum/part_image.sum", old_sum_p)
        extract_tar_member(official_plain_fdat, idx_old, "0700_part_image/dev/nflasha5", old_5_p)
        recomp_sum = update_part_image_sum(old_sum_p.read_bytes(), {
            "dev/nflasha15": (ap_ext2_stock.read_bytes(), ext_15.read_bytes()),
            "dev/nflasha8": (cp_fat12_stock.read_bytes(), ext_8.read_bytes()),
            "dev/nflasha5": (old_5_p.read_bytes(), ext_5.read_bytes()),
        })
        rec("part_image_sum_exact_match", ext_sum.read_bytes() == recomp_sum, f"{len(recomp_sum)} B")
        for p in (old_sum_p, old_5_p, ext_5, rt_plain):
            p.unlink(missing_ok=True)

        # 5e. e2fsck -fn + strict ext2 incompat + all libs + all 34 UXCs + symlink
        fsck_res = run_cmd([e2fsck_bin, "-fn", str(ext_15)])
        with ext_15.open("rb") as f:
            f.seek(1120)
            rt_incompat = struct.unpack("<I", f.read(4))[0]
        rec("nflasha15_e2fsck_clean_and_strict_ext2", (rt_incompat & ~0x02) == 0,
            {"incompat": hex(rt_incompat), "fsck": fsck_res.stdout.decode("utf-8", "replace").strip().splitlines()[-1]})

        for label, ext_path, exp_sha in expected_libs:
            dump_p = tmp / f"dump_{label}"
            run_cmd([debugfs_bin, "-R", f"dump {ext_path} {dump_p}", str(ext_15)])
            got_sha = sha256_file(dump_p)
            st = run_cmd([debugfs_bin, "-R", f"stat {ext_path}", str(ext_15)]).stdout.decode("utf-8", "replace")
            ok_meta = ("Mode:  0555" in st and "User: 57285" in st and "Group:  1000" in st)
            rec(f"nflasha15_lib_{label}", got_sha == exp_sha and ok_meta,
                {"sha256": got_sha[:16], "meta_0555_57285_1000": ok_meta})
            dump_p.unlink()

        if expected_uxcs:
            uxc_ok = 0
            for uname, exp_sha in expected_uxcs:
                dump_p = tmp / f"dump_{uname}"
                run_cmd([debugfs_bin, "-R", f"dump /share/app/{uname} {dump_p}", str(ext_15)])
                got_sha = sha256_file(dump_p)
                st = run_cmd([debugfs_bin, "-R", f"stat /share/app/{uname}", str(ext_15)]).stdout.decode("utf-8", "replace")
                if got_sha == exp_sha and "Mode:  0644" in st and "User: 57285" in st and "Group:  1000" in st:
                    uxc_ok += 1
                dump_p.unlink()
            rec("nflasha15_all_34_uxc_banks_exact_sha_and_perms", uxc_ok == 34, f"{uxc_ok}/34")

        st_lut = run_cmd([debugfs_bin, "-R", "stat /data/lut", str(ext_15)]).stdout.decode("utf-8", "replace")
        ok_sym = ("Type: symlink" in st_lut and 'Fast link dest: "/cert/lut"' in st_lut
                  and "User: 57285" in st_lut and "Group:  1000" in st_lut)
        rec("nflasha15_data_lut_symlink_to_cert_lut", ok_sym, "Type: symlink -> /cert/lut")

        # 5f. FAT12 ::/CPAPP-B.BIN exact SHA-256
        cp_dump = tmp / "dump_cp.bin"
        run_cmd([mcopy_bin, "-i", str(ext_8), "::/CPAPP-B.BIN", str(cp_dump)])
        got_cp_sha = sha256_file(cp_dump)
        rec("nflasha8_cpapp_b_exact_sha256", got_cp_sha == expected_cp_sha, got_cp_sha[:16])

    return {
        "bodydata": sign_info,
        "public_key_sha256": sha256_file(public_key_pem),
        "checks_passed": len(checks),
        "checks_total": len(checks),
        "checks": checks,
    }
