# 离线复现与构建指南（Sony ILCE-7M4 6.02）

本指南同时覆盖 **一键完整打包（`python3 build.py`）** 与 **底层分步补丁应用（`tools/apply_unified.py`）**。

> 本仓库不提供任何 Sony 固件镜像、`librawrec*.so` 二进制或签名私钥。

---

## 方式一：一键完整构建 `out/BODYDATA.DAT`（推荐）

### 1. 安装系统依赖（零 Python `pip` 依赖）
- **macOS**：`brew install e2fsprogs mtools openssl git`
- **Ubuntu / Debian**：`sudo apt update && sudo apt install -y e2fsprogs mtools openssl git`

### 2. 准备官方 Sony 6.02 `BODYDATA.DAT`
- 文件大小：`757,480,856` 字节
- SHA-256：`ad6df47a0a93a46336b9920a0d8891d0c766f8c96fa68ebda8685f6c21621188`
- 可独立校验：`python3 scripts/check_sha256.py /path/to/BODYDATA.DAT official-602-bodydata`

### 3. 运行一键构建器

```sh
# 完整融合版（默认：XC 60489debb + Cine EI + ER C1 + M20 + M18 + 34 UXC，自动生成个人 RSA-2048 密钥并完成 15/15 往返校验）
python3 build.py --stock /path/to/BODYDATA.DAT

# 仅 XC + Cine EI
python3 build.py --stock /path/to/BODYDATA.DAT --mode cineei-only

# 使用本地已克隆的上游 XC 仓库（全程无网）与指定私钥
python3 build.py \
  --stock /path/to/BODYDATA.DAT \
  --xc-dir /path/to/a7iv-video-extensions \
  --private-key /path/to/updater_private.pem \
  --declare-version 6.03 \
  --out-dir ./out
```

输出目录 `out/` 包含：
- `BODYDATA.DAT`（加密并签名、已完成完整往返校验）
- `my_updater_private.pem` & `my_updater_public.pem`（或使用指定私钥时导出的 `updater_public.pem`）
- `build_receipt.json`（完整版本、输入输出 SHA-256 与校验项计数）

---

## 方式二：仅应用底层二进制补丁（`tools/apply_unified.py`）

如果你已经手动准备了上游 `xcsilent/a7iv-video-extensions@60489debb` 生成的 `appFw.so`、`CPAPP-B.BIN`、`libmpr.so` 以及官方 `6.02` 的 `libObj.so` 和 34 个共享 `string_*.uxc`，可直接调用零依赖纯 Python 脚本：

### A. 仅叠加 Cine EI（`--cineei-only`）

```sh
python3 tools/apply_unified.py \
  --cineei-only \
  --xc-appfw /path/to/xc/appFw.so \
  --xc-cpapp /path/to/xc/CPAPP-B.BIN \
  --out-dir ./out_cineei
```

预期产物 SHA-256：
- `out_cineei/appFw.cineei.so`：`9177a3ea2edc73ec441140d7bc6f1e0103e64bfdbd39eb69eb9481bde900457e`（预设 `cineei-only-appfw`）
- `out_cineei/CPAPP-B.cineei.BIN`：`dc9d12055221104df2ac821c5cbc23a848774d5ef679d28b217025fdf66ef783`（预设 `cineei-only-cpapp`）

### B. 完整融合版（`--unified`）

```sh
python3 tools/apply_unified.py \
  --unified \
  --xc-appfw /path/to/xc/appFw.so \
  --xc-cpapp /path/to/xc/CPAPP-B.BIN \
  --xc-libmpr /path/to/xc/libmpr.so \
  --stock-libobj /path/to/stock_602/libObj.so \
  --stock-uxc-dir /path/to/stock_602/uxc \
  --out-dir ./out_unified
```

预期产物 SHA-256：
- `out_unified/appFw.merged.so`（276 处补丁）：`3f61be26892befea5466ebc599ff0dc9811eb5cb3f73906f0a00904ce484339b`（预设 `unified-appfw`）
- `out_unified/CPAPP-B.merged.BIN`（26 处补丁）：`2d3bd7c436697599058bc96ddec13ef323711af517ca90d2717f2e63c42bd811`（预设 `unified-cpapp`）
- `out_unified/libmpr.merged.so`（1 处补丁）：`a3e0c502a343a9ec4d8ef588d77b8cde4b51aef32e56194a91bac78cc7cf7bf1`（预设 `unified-libmpr`）
- `out_unified/libObj.merged.so`（5 处补丁，零体积增长）：`56a0ccd6ef8257999c50fc828fdcec27663479f76025800232fe967bc9d09d7d`（预设 `unified-libobj`）
- `out_unified/uxc/string_*.uxc`：34/34 个字库全部完成逐条往返验证（`count = 2248`，`h3 = 0x008c88c8`，逐文件 SHA-256 见 `patches/er_compat/uxc_additions.json`）

---

## 关于历史 `v3e2-once` 离线复现

2026-11-20 阶段的早期 LUT 离线研究（`v3e2-once`）文档已完整归档至 [docs/archive/v3e2-once/REPRODUCE.md](archive/v3e2-once/REPRODUCE.md)，对应的底层 FDAT 重组工具仍保留于 `tools/repack/`。
