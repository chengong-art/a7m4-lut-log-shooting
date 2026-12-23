# Architecture: Cine EI & Unified XC/ER Memory Map (ILCE-7M4 6.02)

本文档记录 **Phase 10 Cine EI** 与 **Unified XC (`60489debb`) + ER (`f1e2e8a7b`)** 融合构建的底层架构、零重叠内存布局与关键机制。

---

## 1. Phase 10 Cine EI 端到端架构

### 1.1 菜单、参数准入与 HAITA 解禁（AP `appFw.so`）
- **Log Shooting 模式全暴露**：放行 `Off (0)` / `Flexible ISO (1)` / `Cine EI Quick (11951)` / `Cine EI (11950)` 在 `PRODUCT_MODEL_LS` 上的菜单可见性、依赖评估器与属性持久化。
- **双原生 ISO 800 / 3200（`0x4029` 双路径）**：打通 Base ISO 切换与读写状态机，使 Cine EI / Cine EI Quick 下可正确在 Base ISO 800 与 Base ISO 3200 之间切换，同时保证 Still / Movie Off / Flexible ISO 原厂路径不受影响。
- **物理 ISO 键与拨轮联动（Phase 10）**：
  - `P10-1`（`0x02ee24fc -> 0x03f7d880`）：在视频模式下将默认 `ISO (0x1b4)` 或 `Follow-Still (0x576)` 键自动提升为 `ISO/EI (0x52c)`，无需恢复出厂设置即可直接呼出原生 EI/ISO 面板。
  - `P10-2`（`0x01be82e8`）：将视频 ISO 拨轮分派切换至原生 `ISO/EI` 处理入口（`0x01bae630`），Still/Off/Flex 自动调 ISO，Cine EI / Cine EI Quick 自动调 EI。
  - `P10-3`（`0x01c162a8/d0/f8/320 -> 0x03f7d8b0`）：在全部 4 个自定义拨轮读取包装器（前拨轮、后拨轮 L/R、控制拨轮）中于视频模式按需将 `0x1b4 -> 0x52c`。
  - `P10-4`（`0x01be8308 -> 0x03f7d900`）：仅在视频且 `log_mode >= 2`（Cine EI / Cine EI Quick，原厂此模式下曝光补偿本身禁用）时将原厂曝光补偿拨轮（`0x1e0`）自动路由至 `0x01bae630` 调节 EI；Still 与 Off/Flex 保持 100% 原厂行为。

### 1.2 AP → CP 实时取景 EI 桥接（`'LUT1' op=4`）与 VEF 回放隔离
- **控制面协议**：AP 侧 EI 变更时通过 XC 的 `'LUT1'` AP→CP 通道发送 `op=4` 控制包，携带当前 `ei_gain`（16-bit 定点，1.0x = `0x0400`）与 `desired_disp_mode` 状态。
- **CP 侧 MLUT 增益与旁路（`patches/cineei/src/cp_xc_latest_cave.c`）**：
  - `k60_mlut_ei_gain_v2`：在 Cine EI 实时取景管线中对非录制显示通道施加精确 EI 曝光偏移增益，同时确保录制流（`out0/REC`）保持原生 S-Log3 零偏移（仅预览增益变化、不破坏机内录制的 Log 曝光曲线）。
  - **VEF 回放 `4x` 增益隔离**：两处钩子均通过 `is_vef_playback_ch(ch)` 显式检查 XC 的只读回放掩码位（`0x01567FC0`），确保回放（VEF）期间完整保留 XC 原生的 `4x` 增益行为而不被误截断为 `1x`。

---

## 2. 非重叠 AP / CP 内存与资源保留表

全部 276 处 AP 补丁、26 处 CP 补丁、1 处 `libmpr.so` 补丁、5 处 `libObj.so` 补丁与 34 个 UXC 字库均经字节级冲突审计（**0 重叠、0 杂散字节**）：

### 2.1 AP (`appFw.so`) 布局
| 区域 | VA 范围 | 占用方 | 说明 |
|---|---|---|---|
| `PT_LOAD#0` RX Cave | `0x03F7D300 .. 0x03F7D980` | Phase 10 Cine EI | 菜单、EI 桥接、LiveView T3、物理 ISO/EI 键与拨轮补丁洞 |
| `PT_LOAD#0` RX Cave | `0x03F7DA00 .. 0x03F7FB19` | ER M20 | Waveform V2 + Level AP 渲染与 UI 逻辑 |
| `PT_LOAD#0` RX Cave | `0x03F81000 .. 0x03F86308` | ER M18 | LCD 色彩校准 AP 工作台与桥接代码 |
| `PT_LOAD#1` `p_memsz` | `0x03E949B8 -> 0x03E969B8` | Shared (M20 + M18) | 单次扩充 +8 KiB（`end_va = 0x08F63000`），避免多处修改 PHDR |
| `PT_LOAD#1` `.bss` RW | `0x08F5FFD0 .. 0x08F60FFF` | Latest XC (`60489debb`) | XC 原生状态区（完整保留） |
| `PT_LOAD#1` `.bss` RW | `0x08F61000 .. 0x08F61AB8` | ER M20 | Waveform V2 / Level 运行时状态 |
| `PT_LOAD#1` `.bss` RW | `0x08F62000 .. 0x08F62F48` | ER M18 | LCD 色彩校准运行时状态 |

### 2.2 CP (`CPAPP-B.BIN`) 布局
| 区域 | VA / 文件偏移 | 占用方 | 说明 |
|---|---|---|---|
| Stream Cave | `0x01564410 .. 0x015679AC` | Latest XC (`60489debb`) | XC 原生流/MLUT 代码（完整保留） |
| Stream Cave | `0x015679C0 .. 0x01567EA7` (`fo 0x00F435B0`) | Phase 10 Cine EI | 1,255 B CP Cine EI MLUT 增益与旁路代码 |
| Stream RAM | `0x01567F00 .. 0x01567F64` | Phase 10 Cine EI | 通道缓存与 EI 诊断字 |
| Tail Reserved | `0x01567FC0 .. 0x01568000` | Latest XC (`60489debb`) | XC VEF 回放掩码（仅只读查询，绝不覆写） |
| Data RX Cave | `0x01045D00 .. 0x01045DB4` (`fo 0x00F3DD00`) | Shared CP `ext2` Loader | 共享 32 KiB 永久 RX 搬运与 MMU 属性设置（`0x00D6EEB4: 0x029D8000 -> 0x029D0000`） |
| Data RX Bridges | `0x01045E00 .. 0x01045E28` (`fo 0x00F3DE00`) | ER M20 | 5 条 Thumb-2 桥接跳转 |
| Data RX Bridges | `0x01045E80 .. 0x01045EA8` (`fo 0x00F3DE80`) | ER M18 | 5 条 Thumb-2 桥接跳转 |
| Ext2 32 KB RX | `0x02AF8000 .. 0x02AF8BA0` (`fo 0x00F44000`) | ER M20 | OPD 采集器 + WFM3 打包代码 |
| Ext2 32 KB RX | `0x02AFC000 .. 0x02AFC960` (`fo 0x00F48000`) | ER M18 | VPH P1 增益/矩阵/Gamma 实时校准代码 |
| CP RW State | `0x00117040 .. 0x00117840` | ER M18 | 校准参数表与激活状态 |
| CP RW State | `0x001178C0 .. 0x00117EB4` | ER M20 | 波形图/方向状态缓冲区 |

### 2.3 `libObj.so` 与 34 语种 UXC 字库
- **`libObj.so`（零体积增长）**：仅 5 处共 363 字节差量（`patches/er_compat/m18_libobj_patches.json`），用于挂接 M18 工作台事件推送，保持文件大小 `2,884,880 B` 不变。
- **34 语种 UXC 字库融合**：所有 34 个共享 `string_*.uxc` 文件在单次处理中合并 M18 的 6 个字符串 ID（`0x0204E89F .. 0x0204E8A4`）与 M20 的 8 个字符串 ID（`0x0204E8C0 .. 0x0204E8C7`），统一更新 `count = 2248` 与 Sony `libObj` 头字段 `h3 = (((count + 1) // 2) << 13) | count = 0x008c88c8`。

---

## 3. XC (`60489debb`) ↔ ER (`f1e2e8a7b`) 去重矩阵

合并时已对 XC 与 ER 功能重叠项做显式裁决，**绝不重复打补丁**：
- **保留 Latest XC 原生实现**：Open Gate 3:2、RAW 视频输出（`librawrec.so` + `librawrec_core.so`）、User LUT 导入/加载、Anamorphic 解挤压、30 分钟录制/温控/基础解锁（已在 XC `60489debb` 中存在）。
- **叠加 ER 独有功能**：C1 四件套（M04 副厂电池、M10 隐藏白平衡、M13 弹窗移除、M14 媒体测速解除）、M20 实时曝光波形图 V2 + 水平仪、M18 机内 LCD 色彩校准。
- **叠加本项目原创功能**：Phase 10 Cine EI / Cine EI Quick 完整闭环。
