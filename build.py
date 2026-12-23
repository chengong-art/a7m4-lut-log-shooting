#!/usr/bin/env python3
"""一键离线构建脚本 — Sony α7 IV (ILCE-7M4) 6.02 Cine EI + Unified XC/ER 固件包

只需自备 Sony 官方 6.02 `BODYDATA.DAT`（放入本目录或通过 `--stock` 指定），运行：
    python3 build.py

本脚本自动完成（全程离线除首次拉取上游 XC 开源补丁外，零 Python 第三方 pip 依赖）：
  1. 检查系统工具（openssl / debugfs / e2fsck / mcopy / mdir / git）
  2. 核对官方 6.02 BODYDATA.DAT 大小与 SHA-256
  3. 自动获取固定版本上游 xcsilent/a7iv-video-extensions (60489debb) 并应用基础补丁
  4. 应用本项目 Cine EI + ER C1/M20/M18 统一补丁（或 --mode cineei-only）并核对全部 SHA-256
  5. 自动生成个人 RSA-2048 签名密钥对（或使用 --private-key 指定的已有私钥）
  6. 打包加密并签名 out/BODYDATA.DAT，随后自动执行完整 15/15 往返校验
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import pack_bodydata as PB  # noqa: E402

XC_REPO_URL = "https://github.com/xcsilent/a7iv-video-extensions.git"
XC_PINNED_COMMIT = "60489debb69cda069b67ee6f1a75e9c1cfc97c689d5710802d39c1df06c9dad4"

OFFICIAL_CANDIDATE_NAMES = (
    "BODYDATA.DAT",
    "ILCE-7M4-6.02.DAT",
    "bodydata.dat",
)


def preflight_tools(*, need_git: bool) -> dict[str, str]:
    required = ["openssl", "debugfs", "e2fsck", "mcopy", "mdir"]
    if need_git:
        required.append("git")
    found: dict[str, str] = {}
    missing: list[str] = []
    for name in required:
        p = PB.find_tool(name)
        if p:
            found[name] = p
        else:
            missing.append(name)
    if missing:
        sys_name = platform.system()
        print("错误：缺少以下系统命令行工具：", ", ".join(missing), file=sys.stderr)
        if sys_name == "Darwin":
            print("\n请在 macOS 终端执行以下命令一键安装：", file=sys.stderr)
            print("  brew install e2fsprogs mtools openssl git", file=sys.stderr)
            print("（安装后无需手动配置 PATH，本脚本会自动识别 Homebrew 路径）", file=sys.stderr)
        else:
            print("\n请在 Linux 终端执行以下命令安装：", file=sys.stderr)
            print("  sudo apt update && sudo apt install -y e2fsprogs mtools openssl git", file=sys.stderr)
        raise SystemExit(2)
    return found


def locate_official_dat(explicit: Path | None) -> Path:
    if explicit is not None:
        if not explicit.is_file():
            print(f"错误：找不到指定的官方固件文件：{explicit}", file=sys.stderr)
            raise SystemExit(2)
        return explicit.resolve()

    for base in (Path.cwd(), REPO_ROOT):
        for name in OFFICIAL_CANDIDATE_NAMES:
            cand = base / name
            if cand.is_file():
                return cand.resolve()

    print("未找到 Sony α7 IV (ILCE-7M4) 官方 6.02 BODYDATA.DAT！\n", file=sys.stderr)
    print("请按以下步骤准备官方原版固件：", file=sys.stderr)
    print("  1. 前往 Sony 官方支持页下载 ILCE-7M4 Ver. 6.02 固件（BODYDATA.DAT）：", file=sys.stderr)
    print("     https://support.sony.jp/electronics/support/software/00400195", file=sys.stderr)
    print("     （或中国区/国际区 Sony 官网 α7 IV Ver.6.02 更新页面）", file=sys.stderr)
    print("  2. 将下载的 BODYDATA.DAT 放到本仓库根目录，或通过参数指定路径：", file=sys.stderr)
    print("     python3 build.py --stock /你的路径/BODYDATA.DAT", file=sys.stderr)
    print(f"  3. 官方文件固定大小：{PB.OFFICIAL_DAT_SIZE:,} 字节，SHA-256：{PB.OFFICIAL_DAT_SHA256}", file=sys.stderr)
    raise SystemExit(2)


def ensure_xc_repo(explicit_xc_dir: Path | None, cache_dir: Path, git_bin: str | None) -> Path:
    if explicit_xc_dir is not None:
        apply_py = explicit_xc_dir / "patch/apply.py"
        if not apply_py.is_file():
            raise RuntimeError(f"指定的 --xc-dir 缺少 patch/apply.py：{explicit_xc_dir}")
        return explicit_xc_dir.resolve()

    xc_dir = cache_dir / "xc"
    if (xc_dir / "patch/apply.py").is_file():
        cur_head = PB.run_cmd([git_bin, "-C", str(xc_dir), "rev-parse", "HEAD"]).stdout.decode().strip()
        if cur_head == XC_PINNED_COMMIT:
            print(f"  复用已缓存的上游 XC 仓库（{XC_PINNED_COMMIT[:9]}）")
            return xc_dir
        shutil.rmtree(xc_dir)

    xc_dir.parent.mkdir(parents=True, exist_ok=True)
    print(f"  正在获取上游 xcsilent/a7iv-video-extensions @ {XC_PINNED_COMMIT[:9]} ...")
    PB.run_cmd([git_bin, "init", str(xc_dir)])
    PB.run_cmd([git_bin, "-C", str(xc_dir), "remote", "add", "origin", XC_REPO_URL])
    PB.run_cmd([git_bin, "-C", str(xc_dir), "fetch", "--depth", "1", "origin", XC_PINNED_COMMIT])
    PB.run_cmd([git_bin, "-C", str(xc_dir), "checkout", "--detach", "FETCH_HEAD"])
    return xc_dir


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Sony ILCE-7M4 (6.02) 一键构建 Cine EI + Unified XC/ER 固件包 (BODYDATA.DAT)",
    )
    ap.add_argument("--stock", type=Path, help="官方 Sony 6.02 BODYDATA.DAT 路径（省略时自动查找当前目录）")
    ap.add_argument("--mode", choices=("unified", "cineei-only"), default="unified",
                    help="unified（默认：XC + Cine EI + ER C1/M20/M18）或 cineei-only（XC + Cine EI）")
    ap.add_argument("--declare-version", default="6.03",
                    help="写入 BODYDATA.DAT 头的版本号（默认 6.03，可改为 6.01）")
    ap.add_argument("--private-key", type=Path,
                    help="已有 RSA-2048 私钥 PEM 路径（省略时自动在 out/ 生成个人密钥对）")
    ap.add_argument("--xc-dir", type=Path,
                    help="本地已克隆的 xcsilent/a7iv-video-extensions (60489debb) 目录（离线构建时使用）")
    ap.add_argument("--out-dir", type=Path, default=REPO_ROOT / "out",
                    help="输出目录（默认 ./out）")
    ap.add_argument("--work-dir", type=Path, default=None,
                    help="临时工作目录（默认在系统临时目录自动创建并清理）")
    ap.add_argument("--keep-work", action="store_true", help="保留中间临时文件（用于调试）")
    args = ap.parse_args()

    print("=== Sony α7 IV (ILCE-7M4) 6.02 一键构建器 ===")
    print(f"构建模式：{args.mode} | 声明版本：{args.declare_version}\n")

    # 1. Preflight tools & locate official 6.02 BODYDATA.DAT
    print("[1/7] 检查系统工具与官方 6.02 BODYDATA.DAT ...")
    tools = preflight_tools(need_git=(args.xc_dir is None))
    stock_dat = locate_official_dat(args.stock)
    stock_sz = stock_dat.stat().st_size
    if stock_sz != PB.OFFICIAL_DAT_SIZE:
        raise SystemExit(f"错误：官方固件大小不匹配（{stock_sz:,} != {PB.OFFICIAL_DAT_SIZE:,}）：{stock_dat}")
    stock_sha = PB.sha256_file(stock_dat)
    if stock_sha != PB.OFFICIAL_DAT_SHA256:
        raise SystemExit(
            f"错误：官方 6.02 BODYDATA.DAT SHA-256 校验失败！\n"
            f"  实际：{stock_sha}\n  预期：{PB.OFFICIAL_DAT_SHA256}"
        )
    print(f"  官方 6.02 BODYDATA.DAT 校验通过（{stock_sz:,} B, {stock_sha[:16]}...）")

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Prepare work directory (auto-cleaned unless --work-dir or --keep-work)
    managed_tmp = None
    if args.work_dir is not None:
        work_root = args.work_dir.resolve()
        work_root.mkdir(parents=True, exist_ok=True)
    else:
        managed_tmp = tempfile.TemporaryDirectory(prefix="a7m4_build_")
        work_root = Path(managed_tmp.name)

    try:
        # 2. Ensure upstream XC (60489debb)
        print("[2/7] 准备上游 xcsilent/a7iv-video-extensions (60489debb) ...")
        cache_dir = (work_root / "cache") if args.work_dir is not None else (REPO_ROOT / ".cache")
        xc_dir = ensure_xc_repo(args.xc_dir, cache_dir, tools.get("git"))

        # 3. Decode official BODYDATA.DAT & extract stock partitions & files
        print("[3/7] 解包官方 6.02 BODYDATA.DAT 并提取原厂组件 ...")
        plain_official = work_root / "official_602.fdat"
        dec = PB.decode_bodydata(stock_dat, plain_official, work_dir=work_root)
        if dec["plaintext_sha256"] != PB.OFFICIAL_PLAIN_SHA256:
            raise RuntimeError(f"官方明文 FDAT SHA-256 异常：{dec['plaintext_sha256']}")

        tidx = PB.tar_index(plain_official)
        ap_ext2_stock = work_root / "ap-official.ext2"
        cp_fat12_stock = work_root / "cp-official.fat12"
        PB.extract_tar_member(plain_official, tidx, "0700_part_image/dev/nflasha15", ap_ext2_stock)
        PB.extract_tar_member(plain_official, tidx, "0700_part_image/dev/nflasha8", cp_fat12_stock)

        stock_comp = work_root / "stock_components"
        stock_comp.mkdir(parents=True, exist_ok=True)
        debugfs_bin = tools["debugfs"]
        mcopy_bin = tools["mcopy"]
        PB.run_cmd([debugfs_bin, "-R", f"dump /lib/appFw.so {stock_comp / 'appFw.so'}", str(ap_ext2_stock)])
        PB.run_cmd([debugfs_bin, "-R", f"dump /lib/libmpr.so {stock_comp / 'libmpr.so'}", str(ap_ext2_stock)])
        PB.run_cmd([debugfs_bin, "-R", f"dump /lib/libObj.so {stock_comp / 'libObj.so'}", str(ap_ext2_stock)])
        PB.run_cmd([mcopy_bin, "-i", str(cp_fat12_stock), "::/CPAPP-B.BIN", str(stock_comp / "CPAPP-B.BIN")])

        stock_uxc_dir = None
        if args.mode == "unified":
            stock_uxc_dir = work_root / "stock_uxc"
            stock_uxc_dir.mkdir(parents=True, exist_ok=True)
            ls_out = PB.run_cmd([debugfs_bin, "-R", "ls -p /share/app", str(ap_ext2_stock)]).stdout.decode("utf-8", "replace")
            uxc_names: list[str] = []
            for line in ls_out.splitlines():
                parts = line.split("/")
                if len(parts) < 6:
                    continue
                nm = parts[5]
                if (nm.startswith("string_") and nm.endswith(".uxc")
                        and not any(nm.endswith(s) for s in ("_f.uxc", "_g.uxc", "_func_j.uxc", "_horizontal.uxc", "_vertical.uxc"))):
                    uxc_names.append(nm)
            if len(uxc_names) != 34:
                raise RuntimeError(f"原厂 ext2 中应有 34 个共享 UXC 字库，实际找到 {len(uxc_names)} 个")
            dump_cmds = "\n".join(f'dump /share/app/{nm} "{stock_uxc_dir / nm}"' for nm in sorted(uxc_names)) + "\n"
            dump_cmd_file = work_root / "dump_uxc.cmd"
            dump_cmd_file.write_text(dump_cmds, encoding="utf-8")
            PB.run_cmd([debugfs_bin, "-f", str(dump_cmd_file), str(ap_ext2_stock)])
        print("  已提取原厂 appFw.so / libmpr.so / libObj.so / CPAPP-B.BIN" + (" + 34 个 UXC 字库" if stock_uxc_dir else ""))

        # 4. Run upstream XC patch/apply.py
        print("[4/7] 应用上游 XC (60489debb) 基础补丁 ...")
        xc_out = work_root / "xc_rebuilt"
        if xc_out.exists():
            shutil.rmtree(xc_out)
        PB.run_cmd([
            sys.executable, "-B", str(xc_dir / "patch/apply.py"),
            "--base", str(stock_comp),
            "--out", str(xc_out),
        ])
        print("  上游 XC 基线构建完成（含 librawrec.so / librawrec_core.so）")

        # 5. Apply our patches via tools/apply_unified.py
        print(f"[5/7] 应用本项目补丁（--{args.mode}）并校验全部 SHA-256 ...")
        patched_dir = work_root / "patched"
        if patched_dir.exists():
            shutil.rmtree(patched_dir)
        apply_cmd = [
            sys.executable, "-B", str(REPO_ROOT / "tools/apply_unified.py"),
            f"--{args.mode}",
            "--xc-appfw", str(xc_out / "appFw.so"),
            "--xc-cpapp", str(xc_out / "CPAPP-B.BIN"),
            "--out-dir", str(patched_dir),
        ]
        if args.mode == "unified":
            apply_cmd += [
                "--xc-libmpr", str(xc_out / "libmpr.so"),
                "--stock-libobj", str(stock_comp / "libObj.so"),
                "--stock-uxc-dir", str(stock_uxc_dir),
            ]
        res_apply = PB.run_cmd(apply_cmd)
        for line in res_apply.stdout.decode("utf-8", "replace").splitlines():
            print("  " + line)

        # 6. Prepare RSA-2048 keypair
        print("[6/7] 准备 RSA-2048 签名密钥对 ...")
        priv_pem, pub_pem, gen_new = PB.ensure_rsa2048_keypair(args.private_key, out_dir)
        if args.private_key is not None:
            print(f"  使用指定私钥：{priv_pem}")
            print(f"  对应公钥已导出：{pub_pem} (sha256={PB.sha256_file(pub_pem)[:16]}...)")
        elif gen_new:
            print(f"  已自动生成全新个人 RSA-2048 密钥对：")
            print(f"    私钥（请妥善保管，切勿上传）：{priv_pem}")
            print(f"    公钥（用于解锁相机更新器）：  {pub_pem} (sha256={PB.sha256_file(pub_pem)[:16]}...)")
        else:
            print(f"  复用已有个人私钥：{priv_pem}")
            print(f"  对应公钥：{pub_pem} (sha256={PB.sha256_file(pub_pem)[:16]}...)")

        # 7. Pack, encrypt, sign, and 15/15 round-trip verify out/BODYDATA.DAT
        print(f"[7/7] 打包、加密签名并执行完整往返校验 -> {out_dir / 'BODYDATA.DAT'} ...")
        if args.mode == "unified":
            lib_files = [
                (patched_dir / "appFw.merged.so", "/lib/appFw.so", True),
                (patched_dir / "libmpr.merged.so", "/lib/libmpr.so", True),
                (patched_dir / "libObj.merged.so", "/lib/libObj.so", True),
                (xc_out / "librawrec.so", "/lib/librawrec.so", False),
                (xc_out / "librawrec_core.so", "/lib/librawrec_core.so", False),
            ]
            cp_bin_path = patched_dir / "CPAPP-B.merged.BIN"
            uxc_in_dir = patched_dir / "uxc"
        else:
            lib_files = [
                (patched_dir / "appFw.cineei.so", "/lib/appFw.so", True),
                (xc_out / "libmpr.so", "/lib/libmpr.so", True),
                (xc_out / "librawrec.so", "/lib/librawrec.so", False),
                (xc_out / "librawrec_core.so", "/lib/librawrec_core.so", False),
            ]
            cp_bin_path = patched_dir / "CPAPP-B.cineei.BIN"
            uxc_in_dir = None

        out_dat = out_dir / "BODYDATA.DAT"
        verify_res = PB.pack_and_verify_bodydata(
            official_dat=stock_dat,
            official_plain_fdat=plain_official,
            ap_ext2_stock=ap_ext2_stock,
            cp_fat12_stock=cp_fat12_stock,
            lib_files=lib_files,
            uxc_dir=uxc_in_dir,
            cp_bin_path=cp_bin_path,
            private_key_pem=priv_pem,
            public_key_pem=pub_pem,
            out_dat=out_dat,
            declare_version=args.declare_version,
            work_dir=work_root / "pack",
        )

        manifest = {
            "schema": "a7m4-one-click-build-receipt/1",
            "mode": args.mode,
            "declared_version": args.declare_version,
            "xc_commit": XC_PINNED_COMMIT,
            "output_bodydata": str(out_dat),
            "output_bytes": verify_res["bodydata"]["output_bytes"],
            "output_sha256": verify_res["bodydata"]["output_sha256"],
            "public_key": str(pub_pem),
            "public_key_sha256": verify_res["public_key_sha256"],
            "checks_passed": verify_res["checks_passed"],
            "checks_total": verify_res["checks_total"],
        }
        (out_dir / "build_receipt.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        print("\n============================================================")
        print(f"构建与校验全部通过！（{verify_res['checks_passed']}/{verify_res['checks_total']} PASS）")
        print(f"  输出固件：{out_dat}")
        print(f"  文件大小：{verify_res['bodydata']['output_bytes']:,} 字节")
        print(f"  SHA-256 ：{verify_res['bodydata']['output_sha256']}")
        print(f"  配对公钥：{pub_pem}")
        print("============================================================")
        print("\n下一步安装指引（请务必使用满电原厂电池，风险自担）：")
        print(f"  1. 先使用配对公钥 ({pub_pem.name}) 通过 xcsilent Android USB-C OTG Toolbox 或 Erlla 工具解锁机身更新器（p1）")
        print("  2. 将 out/BODYDATA.DAT 复制到相机 SD 卡根目录（确认安全弹出 SD 卡）")
        print("  3. 断开 USB，在相机菜单进入：设置 -> 设置选项 -> 版本 -> 软件更新")
        print("  4. 更新完成后建议拔插一次电池彻底冷启动（WBI3 已自动写入）")
        print("  5. 如遇异常，请使用土豆大佬的 Camera Recover 与硬件开发板恢复备份")
        return 0
    finally:
        if managed_tmp is not None and not args.keep_work:
            managed_tmp.cleanup()
        elif args.work_dir is not None and not args.keep_work:
            for nm in ("official_602.fdat", "ap-official.ext2", "cp-official.fat12", "stock_components", "stock_uxc", "xc_rebuilt", "patched", "pack", "dump_uxc.cmd"):
                p = work_root / nm
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                elif p.is_file():
                    p.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
