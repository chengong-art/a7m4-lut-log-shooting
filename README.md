# Sony α7 IV (ILCE-7M4) 6.02 · Cine EI & Unified XC/ER 一键构建套件

> **零 Python 第三方依赖 · 3 步傻瓜式构建 · Patch-Only 开源仓库（`PolyForm-Noncommercial-1.0.0`）**
>
> 本仓库仅包含纯补丁定义、原创 C/ASM 源码与离线构建脚本，**不分发任何 Sony 原厂/修改后固件二进制或私钥**。
> 你只需放入自己下载的 Sony 官方 `6.02` `BODYDATA.DAT`，运行 **`python3 build.py`** 即可自动生成并完成 **15/15 往返校验** 的可刷写 `out/BODYDATA.DAT`！

Sony α7 IV / ILCE-7M4 · 目标官方基线 `6.02` · 上游集成 `xcsilent/a7iv-video-extensions@60489debb` + `Erlla/sony-a7m4-custom-firmware@f1e2e8a7b`

---

## 3 步傻瓜式快速开始（推荐）

### 第 1 步：安装 4 个系统小工具（仅首次需要，无需 `pip install`）

- **macOS**：
  ```sh
  brew install e2fsprogs mtools openssl git
  ```
  > 无需手动配置 `PATH`，`build.py` 会自动识别 macOS Homebrew 路径。
- **Ubuntu / Debian Linux**：
  ```sh
  sudo apt update && sudo apt install -y e2fsprogs mtools openssl git
  ```

### 第 2 步：下载 Sony 官方 6.02 `BODYDATA.DAT`

从 [Sony 官方 α7 IV Ver.6.02 固件下载页](https://support.sony.jp/electronics/support/software/00400195)（或中国区/国际区 Sony 官网）下载官方原版 `BODYDATA.DAT`（固定大小 `757,480,856` 字节），直接放到本仓库根目录即可。

### 第 3 步：一键构建并自动校验

```sh
git clone https://github.com/chengong-art/a7m4-lut-log-shooting.git
cd a7m4-lut-log-shooting
# 把下载好的官方 6.02 BODYDATA.DAT 放到当前目录，然后运行：
python3 build.py
```

脚本会在 1–2 分钟内自动完成：
1. 核对官方 6.02 `BODYDATA.DAT` SHA-256；
2. 自动拉取固定提交的上游 `xcsilent/a7iv-video-extensions@60489debb` 并构建 XC 基线；
3. 应用本项目 **Phase 10 Cine EI + ER C1 / M20 / M18** 全部补丁（含 34 语种 UXC 与 `/data/lut -> /cert/lut`）；
4. 自动在 `out/` 生成个人专属 RSA-2048 签名密钥对（`my_updater_private.pem` + `my_updater_public.pem`）；
5. 加密签名生成 `out/BODYDATA.DAT`，并自动执行 **15/15 完整往返校验**（RSA-2048 验签、全量解密、`UDTRFIRM` CRC32、`e2fsck -fn`、全部 6 个二进制与 34 个 UXC 字库精确 SHA-256 核对）。

### 常用可选参数

```sh
# 指定任意位置的官方固件文件
python3 build.py --stock /你的路径/BODYDATA.DAT

# 仅构建 XC + Cine EI（不含 ER 扩展）
python3 build.py --mode cineei-only

# 指定写入固件头的版本号（默认 6.03，也可设为 6.01）
python3 build.py --declare-version 6.01

# 使用你自己已有的 RSA-2048 私钥（跳过自动生成密钥对）
python3 build.py --private-key /path/to/my_updater_private.pem
```

### 安装简明指引（高风险，请自备满电原厂电池并自担风险）

1. 先用 `out/my_updater_public.pem`（或你自己的配对公钥）通过 **xcsilent Android USB-C OTG Toolbox** 或 **Erlla 工具** 解锁机身更新器（`p1`）；
2. 将 `out/BODYDATA.DAT` 复制到相机 SD 卡根目录并安全弹出；
3. 断开 USB，在相机菜单进入：`设置 -> 设置选项 -> 版本 -> 软件更新`；
4. 更新完成后建议拔插一次电池完成彻底冷启动（`WBI3` 标记已自动写入）；
5. 如遇任何异常，请使用 **土豆大佬的 Camera Recover 与硬件开发板** 恢复原厂备份。

---

## 包含哪些功能？

| 模块 | 来源 / 适配 | 主要功能 | 补丁路径 |
|---|---|---|---|
| **Base: Latest XC (`60489debb`)** | 上游 `xcsilent/a7iv-video-extensions`（`build.py` 自动拉取） | Open Gate 3:2、RAW 视频（`librawrec*.so`）、User LUT、Anamorphic 等最新特性 | 自动集成 |
| **Phase 10 Cine EI** | 本项目原创（`patches/cineei/`） | Log Shooting 全档位（Off / Flexible ISO / **Cine EI Quick** / **Cine EI**）、双原生 ISO 800/3200（`0x4029` 双路径）、`'LUT1' op=4` AP→CP EI 桥接（含 VEF 回放 `4x` 增益隔离）、物理 ISO 键 + 视频 ISO/EI 拨轮 + 曝光补偿拨轮自动映射至 EI | `patches/cineei/` |
| **ER C1 Quartet** | 适配自 `Erlla@f1e2e8a7b` | M04 副厂电池告警移除、M10 隐藏白平衡、M13 启动/关机弹窗移除、M14 媒体测速限制解除（`libmpr.so`） | `patches/er_compat/c1_patches.json` |
| **ER M20 (Waveform V2 + Level)** | 适配自 `Erlla@f1e2e8a7b` | 实时曝光波形图 V2 + 直方图/波形图叠加电子水平仪（共存于 XC Open Gate 3:2，共享 32 KB CP RX 加载器） | `patches/er_compat/m20_patches.json` |
| **ER M18 (LCD Color Calibration)** | 适配自 `Erlla@f1e2e8a7b` & `Hearts-Ace` | 机内 LCD 显示色彩校准（VPH P1 增益/矩阵/Gamma 60fps 工作台 + 零体积增长 `libObj.so` 5 处补丁 + 34 语种 UXC 融合） | `patches/er_compat/m18_patches.json` |

---

## 常见问题（FAQ）

- **Q：需要安装 Python 虚拟环境或 `pip install` 吗？**  
  不需要！`build.py`、`tools/pack_bodydata.py`、`tools/apply_unified.py` 全部仅用 Python 3 标准库 + 系统 `openssl`/`e2fsprogs`/`mtools`。如果环境里恰好装了 `numpy`，会自动加速加解密块校验，未安装也可直接运行。
- **Q：为什么不直接上传编译好的 `BODYDATA.DAT`？**  
  `BODYDATA.DAT` 包含 Sony 受版权保护的原厂固件代码，公开仓库严禁再分发任何厂商二进制。使用 `python3 build.py` 在你自己电脑上从官方 6.02 原包本地合成既合法又可逐字节审计。
- **Q：我的相机已经在 6.02 了，为什么默认声明版本是 `6.03`？**  
  Sony 更新器拒绝安装低于当前版本的固件；使用 `6.03` 可确保 6.02 机身直接识别升级（如需其它版本号可传 `--declare-version 6.01` 等）。
- **Q：只想单独打补丁文件、不想打包 `BODYDATA.DAT`？**  
  可直接调用底层的 `tools/apply_unified.py`，详见 [docs/REPRODUCE.md](docs/REPRODUCE.md)。

---

## 仓库目录结构

```text
.
├── build.py                   # 一键构建 + 签名 + 15/15 校验主入口
├── README.md                  # 快速开始与项目总览
├── ACKNOWLEDGEMENTS.md        # 完整上游致谢与许可声明
├── LICENSE                    # PolyForm Noncommercial License 1.0.0
├── CONTRIBUTING.md            # 贡献指南
├── SECURITY.md                # 安全与隐私披露流程
├── patches/
│   ├── cineei/                # 本项目原创 Cine EI 补丁（AP 160 处 / CP 6 处 + C 源码）
│   └── er_compat/             # 适配至最新 XC 的 ER C1 / M20 / M18 补丁、C/ASM 源码及 14 条新增 UXC 字符串
├── tools/
│   ├── apply_unified.py       # 零依赖离线补丁应用与校验工具
│   ├── pack_bodydata.py       # 零依赖 UFU/FDAT 解包、ext2/FAT12 注入、RSA-2048 签名与 15/15 校验器
│   └── repack/                # 历史离线 FDAT 解包/重组参考工具（保留）
├── scripts/
│   └── check_sha256.py        # 独立 SHA-256 校验脚本（支持 --list-presets）
└── docs/
    ├── ARCHITECTURE.md        # AP/CP 零冲突内存图、EI 桥接协议与 XC↔ER 去重矩阵
    ├── REPRODUCE.md           # 详细构建选项与分步复现说明
    ├── STATUS.md              # 实机与离线验证边界、完整 SHA-256 身份表
    └── archive/v3e2-once/     # 2026-11-20 历史离线研究归档文档
```

---

## 特别致谢

本项目站在多位开源社区研究者的成果之上：特别感谢 **`xcsilent/a7iv-video-extensions`**、**`Erlla/sony-a7m4-custom-firmware`**、**`Hearts-Ace/sony-a7r5-custom-firmware`**、**`DavidBuchanan314`**、**`ma1co`**，以及特别感谢 **土豆大佬** 提供的 **Camera Recover**（救砖/恢复工具）与 **硬件开发板**（Multi / 刷机恢复开发板）。完整致谢与许可说明见 [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md)。

---

## 安全、版权与许可

- **零原厂二进制**：本仓库不含任何 Sony 固件文件、私钥、序列号或服务模式写入工具。
- **风险自担**：自定义固件修改存在不可逆硬件风险，本项目不对任何设备损坏、保修失效或数据丢失承担责任；请在充分理解并遵守当地法律的前提下用于个人非商业研究。
- **许可协议**：本仓库原创内容按 **PolyForm Noncommercial License 1.0.0**（`PolyForm-Noncommercial-1.0.0`）授权，允许个人研究、学习与非商业使用，**禁止商业用途**。详见 [LICENSE](LICENSE) 与 [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md)。

> 本项目与 Sony Corporation 无任何关联或官方认可；Sony、α / Alpha、Cine EI 等名称仅用于技术识别。
