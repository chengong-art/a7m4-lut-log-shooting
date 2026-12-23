# 致谢与开源依赖

本项目的 Cine EI 实现、XC/ER 融合适配与离线验证工具站在众多公开固件研究者与开源基础设施的肩膀之上。以下仅列**实际使用或直接适配**的项目。

> 各上游项目均遵循其各自原许可协议。本仓库不重新分发任何第三方二进制或 Sony 原厂固件；`librawrec.so` 与 `librawrec_core.so` 请直接从 `xcsilent/a7iv-video-extensions` 上游获取。

## 核心自定义固件上游

| 项目 | 固定参考修订 / 说明 | 本仓库中的角色 |
|---|---|---|
| [xcsilent/a7iv-video-extensions](https://github.com/xcsilent/a7iv-video-extensions) | `60489debb` | 统一基线（Open Gate 3:2、RAW 视频 `librawrec*.so`、User LUT、Anamorphic 等）。本项目 Phase 10 Cine EI 与 ER 扩展均重定基至此提交，并在 CP 侧保留其 `0x01567FC0` VEF 回放状态与 `'LUT1'` 命令协议。 |
| [Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware) | `f1e2e8a7b`（及早期 FDAT 解码参考 `0332a1fa`） | ER C1 四件套（M04 副厂电池 / M10 隐藏白平衡 / M13 弹窗移除 / M14 媒体测速）、M20（实时曝光波形图 V2 + 直方图水平仪）、M18（机内 LCD 色彩校准 + `libObj` 钩子 + UXC 方案）的原始设计来源。本项目将其重定基并去重整合至 XC `60489debb` 的零冲突内存布局。 |
| [Hearts-Ace/sony-a7r5-custom-firmware](https://github.com/Hearts-Ace/sony-a7r5-custom-firmware) | 上游算法参考 | M18 机内 LCD 色彩校准（VPH P1 管线增益 / 矩阵 / Gamma 工作台）的原始架构参考。 |

## 固件格式、容器与协议研究

| 项目 | 本仓库中的角色 |
|---|---|
| [DavidBuchanan314/fwtool.py (`a7iv` 分支)](https://github.com/DavidBuchanan314/fwtool.py/tree/a7iv) | Sony α7 IV 固件容器格式与解包参考。 |
| [DavidBuchanan314/ILCE-7M4-RE](https://github.com/DavidBuchanan314/ILCE-7M4-RE) | A7M4 平台启动链与底层硬件架构公开研究。 |
| [DavidBuchanan314/Sony-ILCE-7M4-Linux](https://github.com/DavidBuchanan314/Sony-ILCE-7M4-Linux) | 平台 Linux 内核与设备树公开参考。 |
| [ma1co/fwtool.py](https://github.com/ma1co/fwtool.py) | Sony FDAT 容器格式与解包基础实现。 |
| [ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) & [masterflai/pmca-re-reloaded](https://github.com/masterflai/pmca-re-reloaded) | Sony 相机协议、设备接口与升级容器结构研究参考。 |
| [leogenot/sony-a7iv-feature-research](https://github.com/leogenot/sony-a7iv-feature-research) | 早期 `PRODUCT_MODEL_LS` 与 Log Shooting HAITA 规则排除分析，为后续定位并解禁 Cine EI 菜单/参数链奠定了关键起点。 |
| [happyfrog2026/a74-recovery-tools](https://github.com/happyfrog2026/a74-recovery-tools) | 整机备份粒度与原厂恢复流程的交叉对照参考。 |
| **土豆大佬**（Camera Recover & 硬件开发板） | 特别致谢 **土豆大佬** 提供 **Camera Recover** 救砖/恢复工具及其 **Multi / 刷机恢复硬件开发板**，为本项目的真机安全备份、底层调试与可靠救砖恢复提供了关键保障。 |

## 离线分析、编译与验证工具链

| 工具 | 本仓库中的角色 |
|---|---|
| [LLVM / Clang / LLD](https://llvm.org/) | ARMv7-A Thumb-2（CP）与 AArch64（AP）独立补丁洞编译与链接。 |
| [Capstone](https://github.com/capstone-engine/capstone) | AArch64 / ARM / Thumb-2 指令级解码与静态安全审计。 |
| [Unicorn](https://github.com/unicorn-engine/unicorn) | AP/CP 补丁洞、EI 桥接、波形图与屏幕校准的 CPU 级离线执行回放与反事实回归验证。 |
| [QEMU](https://gitlab.com/qemu-project/qemu) | 早期离线启动与只读观察夹具（以外部程序使用，不随本仓库分发）。 |
| [pyelftools](https://github.com/eliben/pyelftools) | ELF 段表、PHDR `p_memsz` 与重定位表检查。 |
| [Dissect (`extfs`)](https://github.com/fox-it/dissect) | 历史离线 ext2 文件系统结构核对。 |
| [CPython](https://github.com/python/cpython) | 全部离线补丁工具（`tools/apply_unified.py` 与 `scripts/check_sha256.py` 均仅使用 Python 标准库）。 |

## 许可与分发边界说明

1. 本仓库原创代码、补丁描述与文档遵循 [PolyForm Noncommercial License 1.0.0](LICENSE)。
2. 历史 `tools/repack/` 中的原厂 `BODYDATA.DAT` 解码器源自 `Erlla/sony-a7m4-custom-firmware` 固定 MIT 提交 `0332a1fa94175f17ef8b9287fa42317c95648791`，保留其原 MIT 许可与署名（见 [tools/repack/THIRD_PARTY_NOTICES.md](tools/repack/THIRD_PARTY_NOTICES.md)）。
3. 上游 `xcsilent/a7iv-video-extensions`、`Erlla/sony-a7m4-custom-firmware`（后续 GPL-3.0 修订）及 `Hearts-Ace/sony-a7r5-custom-firmware` 各自保持其原许可；本仓库仅发布面向其基线的独立重定基补丁规范与自写适配桥接代码，不打包上游或 Sony 的二进制产物。
