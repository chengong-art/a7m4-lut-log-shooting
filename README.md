# Sony α7 IV (ILCE-7M4) 6.02 · Cine EI & Unified XC/ER Patch Kit

> **Patch-Only / Source-Available Release · PolyForm Noncommercial License 1.0.0**
>
> 本仓库仅发布**纯字节补丁（JSON 差量）**、**原创 C/ASM 补丁源码**、**14 条新增 UI 字符串定义**与**离线应用/校验工具**。
> **不分发任何 Sony 原厂或修改后的二进制镜像**（无 `BODYDATA.DAT`、`.fdat`、`appFw.so`、`CPAPP-B.BIN`、`libmpr.so`、`libObj.so`、`librawrec*.so`、`.uxc` 或私钥）。

Sony α7 IV / ILCE-7M4 · 目标官方基线 `6.02` · 上游基线 `xcsilent/a7iv-video-extensions@60489debb` & `Erlla/sony-a7m4-custom-firmware@f1e2e8a7b`

---

## 核心特性总览

本补丁套件将原生级 **Cine EI / Cine EI Quick**（带完整取景 EI 增益、双原生 ISO 800/3200 与物理 ISO/EI 按键及拨轮联动）以及 **Erlla 兼容扩展（C1 四件套 + M20 实时波形图/水平仪 + M18 机内屏幕色彩校准）** 无冲突整合至最新上游 **xcsilent/a7iv-video-extensions (`60489debb`)** 基线之上：

| 模块 | 来源 / 适配 | 主要功能 | 补丁路径 |
|---|---|---|---|
| **Base: Latest XC (`60489debb`)** | 上游 `xcsilent/a7iv-video-extensions`（用户自行构建） | Open Gate 3:2、RAW 视频（`librawrec*.so`）、User LUT、Anamorphic 等最新特性 | 上游基线 |
| **Phase 10 Cine EI** | 本项目原创（`patches/cineei/`） | Log Shooting 全档位（Off / Flexible ISO / **Cine EI Quick** / **Cine EI**）、双原生 ISO 800/3200（`0x4029` 双路径）、`'LUT1' op=4` AP→CP EI 桥接（含 VEF 回放 `4x` 增益隔离）、物理 ISO 键 + 视频 ISO/EI 拨轮 + 曝光补偿拨轮自动映射至 EI | `patches/cineei/` |
| **ER C1 Quartet** | 适配自 `Erlla@f1e2e8a7b` | M04 副厂电池告警移除、M10 隐藏白平衡、M13 启动/关机弹窗移除、M14 媒体测速限制解除（`libmpr.so`） | `patches/er_compat/c1_patches.json` |
| **ER M20 (Waveform V2 + Level)** | 适配自 `Erlla@f1e2e8a7b` | 实时曝光波形图 V2 + 直方图/波形图叠加电子水平仪（共存于 XC Open Gate 3:2，共享 32 KB CP RX 加载器） | `patches/er_compat/m20_patches.json` |
| **ER M18 (LCD Color Calibration)** | 适配自 `Erlla@f1e2e8a7b` & `Hearts-Ace` | 机内 LCD 显示色彩校准（VPH P1 增益/矩阵/Gamma 60fps 工作台 + 零体积增长 `libObj.so` 5 处补丁 + 34 语种 UXC 融合） | `patches/er_compat/m18_patches.json` |

---

## 仓库目录结构

```text
.
├── README.md                  # 项目总览与快速开始
├── ACKNOWLEDGEMENTS.md        # 完整上游致谢与许可声明
├── LICENSE                    # PolyForm Noncommercial License 1.0.0
├── CONTRIBUTING.md            # 贡献指南
├── SECURITY.md                # 安全与隐私披露流程
├── patches/
│   ├── cineei/                # 本项目原创 Cine EI 补丁（AP 160 处 / CP 6 处 + C 源码）
│   └── er_compat/             # 适配至最新 XC 的 ER C1 / M20 / M18 补丁、C/ASM 源码及 14 条新增 UXC 字符串
├── tools/
│   ├── apply_unified.py       # 零外部依赖 Python 标准库离线补丁应用与校验工具
│   └── repack/                # 离线 FDAT 解包/重组参考工具（保留）
├── scripts/
│   └── check_sha256.py        # 独立 SHA-256 校验脚本（支持 --list-presets）
└── docs/
    ├── ARCHITECTURE.md        # AP/CP 零冲突内存图、EI 桥接协议与 XC↔ER 去重矩阵
    ├── REPRODUCE.md           # 从官方 6.02 + 上游 XC 完整复现构建指南
    ├── STATUS.md              # 实机与离线验证边界、完整 SHA-256 身份表
    └── archive/v3e2-once/     # 2026-11-20 历史离线研究归档文档
```

---

## 快速开始（纯离线复现）

你只需自备 Sony 官方 ILCE-7M4 `6.02` 固件，并先按上游 [`xcsilent/a7iv-video-extensions`](https://github.com/xcsilent/a7iv-video-extensions)（提交 `60489debb`）生成基础 `appFw.so`、`CPAPP-B.BIN`、`libmpr.so`（以及上游自带的 `librawrec.so` / `librawrec_core.so`）。

### 1. 仅叠加 Cine EI（`--cineei-only`）

```sh
python3 tools/apply_unified.py \
  --cineei-only \
  --xc-appfw /path/to/xc_60489debb/appFw.so \
  --xc-cpapp /path/to/xc_60489debb/CPAPP-B.BIN \
  --out-dir ./out_cineei
```

### 2. 生成完整融合版（`--unified`：XC + Cine EI + ER C1 + M20 + M18 + 34 UXC）

```sh
python3 tools/apply_unified.py \
  --unified \
  --xc-appfw /path/to/xc_60489debb/appFw.so \
  --xc-cpapp /path/to/xc_60489debb/CPAPP-B.BIN \
  --xc-libmpr /path/to/xc_60489debb/libmpr.so \
  --stock-libobj /path/to/stock_602/libObj.so \
  --stock-uxc-dir /path/to/stock_602/uxc_dir \
  --out-dir ./out_unified
```

`tools/apply_unified.py` 仅使用 Python 3 标准库，自动执行：
1. 输入文件 SHA-256 与每条补丁 `expected_hex` 字节前置守卫；
2. 跨层字节重叠检查（`overlaps == 0`）与零杂散字节检查（`stray_bytes == 0`）；
3. 输出文件完整 SHA-256 核对与 34 个多语言 UXC 字库全量往返校验（校验全部原厂条目无损 + 14 条新增条目 + `libObj` 头公式 `h3 = 0x008c88c8`）。

详细步骤、预期 SHA-256 表与验证边界见 [docs/REPRODUCE.md](docs/REPRODUCE.md)、[docs/STATUS.md](docs/STATUS.md) 与 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 特别致谢

本项目站在多位开源社区研究者的成果之上：特别感谢 **`xcsilent/a7iv-video-extensions`**、**`Erlla/sony-a7m4-custom-firmware`**、**`Hearts-Ace/sony-a7r5-custom-firmware`**、**`DavidBuchanan314`**、**`ma1co`**，以及特别感谢 **土豆大佬** 提供的 **Camera Recover**（救砖/恢复工具）与 **硬件开发板**（Multi / 刷机恢复开发板）。完整致谢与许可说明见 [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md)。

---

## 安全、版权与许可

- **零原厂二进制**：本仓库不含任何 Sony 固件文件、私钥、序列号或服务模式写入工具。
- **风险自担**：自定义固件修改存在不可逆硬件风险，本项目不对任何设备损坏、保修失效或数据丢失承担责任；请在充分理解并遵守当地法律的前提下用于个人非商业研究。
- **许可协议**：本仓库原创内容按 **PolyForm Noncommercial License 1.0.0**（`PolyForm-Noncommercial-1.0.0`）授权，允许个人研究、学习与非商业使用，**禁止商业用途**。详见 [LICENSE](LICENSE) 与 [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md)。

> 本项目与 Sony Corporation 无任何关联或官方认可；Sony、α / Alpha、Cine EI 等名称仅用于技术识别。
