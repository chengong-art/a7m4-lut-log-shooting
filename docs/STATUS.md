# 验证状态与 SHA-256 身份表（ILCE-7M4 6.02）

本文档严格区分**离线审计/仿真验证**与**实机硬件验证**，不把离线通过混同为实机通过。

---

## 1. 功能验证边界矩阵

| 模块 / 阶段 | 离线静态 + Unicorn / 字节审计 | 实机硬件观察状态 | 说明 |
|---|---|---|---|
| **Phase 10 Cine EI（独立叠加于 XC）** | **PASS**（全套 AP/CP 补丁洞、PIE 重定位、EI 桥接、双原生 ISO 800/3200、按键/拨轮提升与反事实负控回归全部通过） | **已实机验证**（ILCE-7M4 6.02） | 实机确认 Log Shooting 四档菜单、Cine EI / Cine EI Quick 切换、双原生 ISO 800/3200、实时取景 EI 增益、物理 ISO 键与拨轮联动正常工作。 |
| **CP VEF 回放 `4x` 增益隔离修复（P1-1）** | **PASS**（128/128 VEF 回放用例 + 8/8 实时拍摄 `out0/REC` 隔离用例） | 待融合包冷启实测 | 补丁已整合至 `patches/cineei/src/cp_xc_latest_cave.c` 与 `cp_cineei_patches.json`。 |
| **Unified Merge（XC `60489debb` + Cine EI + ER C1 + M20 + M18）** | **PASS**（255/255 独立离线审计通过：0 字节重叠、0 杂散字节、M18/M20/Cine EI 全部 Unicorn 回归 + 34/34 UXC 往返校验） | 待整机 SD 更新后冷启实测 | 所有二进制补丁均满足零重叠内存图（见 [ARCHITECTURE.md](ARCHITECTURE.md)）与精确 SHA-256 绑定。 |
| **历史 `v3e2-once`（2026-11-20 归档）** | 离线 FDAT 字节复现通过（`release_ready=false`） | 未实机验证（已归档） | 详见 [docs/archive/v3e2-once/STATUS.md](archive/v3e2-once/STATUS.md)。 |

---

## 2. 权威 SHA-256 身份表

所有摘要均可使用 `python3 scripts/check_sha256.py <file> <preset>`（运行 `--list-presets` 查看全部预设名）独立核对：

| 对象 | 大小 (Bytes) | SHA-256 | 预设名 |
|---|---|---|---|
| Sony 官方 6.02 `BODYDATA.DAT` | `757,480,856` | `ad6df47a0a93a46336b9920a0d8891d0c766f8c96fa68ebda8685f6c21621188` | `official-602-bodydata` |
| Sony 官方 6.02 `libObj.so` | `2,884,880` | `0d4957f95e73b3ab643ef584c53f37de71098d3e353de15d3088651710ca2ba6` | `official-602-libobj` |
| Latest XC (`60489debb`) `appFw.so` | `98,212,632` | `0de401914d89f772c695b72c7d43a0d93c819050fbd19dfaa067018e4f8034b3` | `xc-60489debb-appfw` |
| Latest XC (`60489debb`) `CPAPP-B.BIN` | `16,236,816` | `9a1a0e03906a6a3fe473959603146118177f0b9d0d18ee11c04a80ce959645db` | `xc-60489debb-cpapp` |
| Latest XC (`60489debb`) `libmpr.so` | `3,549,952` | `27de47c38d7c8b89cbf54168c25a568b3985d2542c01d9ac424b0e770dc7abe7` | `xc-60489debb-libmpr` |
| Latest XC (`60489debb`) `librawrec.so`（上游参考） | `71,472` | `8ca8372b1b018123f9984a3a0d829f5c0f12435e3e42b9a6fc91f0fced49be50` | `xc-60489debb-librawrec` |
| Latest XC (`60489debb`) `librawrec_core.so`（上游参考） | `146,664` | `0bf9aa952f7e0ffc194b30fb7d03739fa1a06d037da52da8ff7d9fc4b732804d` | `xc-60489debb-librawrec-core` |
| **Cine EI-Only `appFw.cineei.so`**（160 补丁） | `98,212,632` | `9177a3ea2edc73ec441140d7bc6f1e0103e64bfdbd39eb69eb9481bde900457e` | `cineei-only-appfw` |
| **Cine EI-Only `CPAPP-B.cineei.BIN`**（6 补丁） | `16,236,816` | `dc9d12055221104df2ac821c5cbc23a848774d5ef679d28b217025fdf66ef783` | `cineei-only-cpapp` |
| **Unified `appFw.merged.so`**（276 补丁） | `98,212,632` | `3f61be26892befea5466ebc599ff0dc9811eb5cb3f73906f0a00904ce484339b` | `unified-appfw` |
| **Unified `CPAPP-B.merged.BIN`**（26 补丁） | `16,236,816` | `2d3bd7c436697599058bc96ddec13ef323711af517ca90d2717f2e63c42bd811` | `unified-cpapp` |
| **Unified `libmpr.merged.so`**（1 补丁） | `3,549,952` | `a3e0c502a343a9ec4d8ef588d77b8cde4b51aef32e56194a91bac78cc7cf7bf1` | `unified-libmpr` |
| **Unified `libObj.merged.so`**（5 补丁，零增长） | `2,884,880` | `56a0ccd6ef8257999c50fc828fdcec27663479f76025800232fe967bc9d09d7d` | `unified-libobj` |
| **Unified 34 语种 UXC 字库**（+14 条） | 34 files | 逐文件哈希见 `patches/er_compat/uxc_additions.json`（`count=2248`, `h3=0x008c88c8`） | — |
