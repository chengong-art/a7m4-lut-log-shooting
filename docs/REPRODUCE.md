# 离线复现与构建指南（Sony ILCE-7M4 6.02）

本指南说明如何从**你自备的 Sony 官方 6.02 固件**与**上游开源仓库**完全离线复现本项目的补丁产物，并逐字节核对 SHA-256。

> 本仓库不提供任何 Sony 固件镜像、`librawrec*.so` 二进制或签名密钥。所有构建步骤均在本地离线完成。

---

## 前置准备

1. **Python 3.10+**（`tools/apply_unified.py` 与 `scripts/check_sha256.py` 仅依赖 Python 标准库，无需 `pip install`）。
2. **Sony 官方 ILCE-7M4 `6.02` `BODYDATA.DAT`**：
   - 文件大小：`757,480,856` 字节
   - SHA-256：`ad6df47a0a93a46336b9920a0d8891d0c766f8c96fa68ebda8685f6c21621188`
   - 校验命令：
     ```sh
     python3 scripts/check_sha256.py /path/to/BODYDATA.DAT official-602-bodydata
     ```
3. **上游 `xcsilent/a7iv-video-extensions` (`60489debb`) 产物**：
   - 按上游仓库说明，以官方 `6.02` 固件为输入生成 `appFw.so`、`CPAPP-B.BIN`、`libmpr.so`（以及上游自带的 `librawrec.so` 和 `librawrec_core.so`）。
   - 用本仓库脚本核对输入基线 SHA-256：
     ```sh
     python3 scripts/check_sha256.py /path/to/xc/appFw.so xc-60489debb-appfw
     python3 scripts/check_sha256.py /path/to/xc/CPAPP-B.BIN xc-60489debb-cpapp
     python3 scripts/check_sha256.py /path/to/xc/libmpr.so xc-60489debb-libmpr
     ```
4. **若构建完整融合版（`--unified`）**，还需从官方 `6.02` AP 分区（`nflasha15` ext2）提取：
   - `/lib/libObj.so`（SHA-256：`0d4957f95e73b3ab643ef584c53f37de71098d3e353de15d3088651710ca2ba6`，可用 `official-602-libobj` 预设校验）
   - `/share/app/string_*.uxc` 中的 34 个共享语言 UXC 文件（不含 `*_f.uxc`、`*_g.uxc`、`*_func_j.uxc`、`*_horizontal.uxc`、`*_vertical.uxc`）

---

## 模式 A：仅叠加 Cine EI（`--cineei-only`）

仅在 Latest XC (`60489debb`) 基础上应用 Phase 10 Cine EI（160 处 AP 补丁 + 6 处 CP 补丁）：

```sh
python3 tools/apply_unified.py \
  --cineei-only \
  --xc-appfw /path/to/xc/appFw.so \
  --xc-cpapp /path/to/xc/CPAPP-B.BIN \
  --out-dir ./out_cineei
```

预期产物 SHA-256（可用 `scripts/check_sha256.py` 独立复核）：
- `out_cineei/appFw.cineei.so`：`9177a3ea2edc73ec441140d7bc6f1e0103e64bfdbd39eb69eb9481bde900457e`（预设 `cineei-only-appfw`）
- `out_cineei/CPAPP-B.cineei.BIN`：`dc9d12055221104df2ac821c5cbc23a848774d5ef679d28b217025fdf66ef783`（预设 `cineei-only-cpapp`）

---

## 模式 B：完整融合版（`--unified`，推荐）

在 Latest XC (`60489debb`) 上一键应用 **Phase 10 Cine EI + ER C1 (M04/M10/M13/M14) + ER M20 (Waveform V2 + Level) + ER M18 (LCD Color Calibration + libObj + 34 UXCs)**：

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

> 提示：完整运行时还需要搭配上游 `xcsilent/a7iv-video-extensions@60489debb` 生成的 `librawrec.so`（`8ca8372b...`）与 `librawrec_core.so`（`0bf9aa95...`），请直接从上游构建获取。

---

## 关于历史 `v3e2-once` 离线复现

2026-11-20 阶段的早期 LUT 离线研究（`v3e2-once`）文档已完整归档至 [docs/archive/v3e2-once/REPRODUCE.md](archive/v3e2-once/REPRODUCE.md)，对应的底层 FDAT 重组工具仍保留于 `tools/repack/`。
