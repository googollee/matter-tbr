---
type: design
review: review.md#design
---

# matter-tbr 设计

## 概述

系统由三部分组成：运行在开发板上的固件、运行在 HA 里的自定义集成，以及把配置变成可烧录产物的构建脚本。

固件让开发板同时成为 Thread 边界路由器和 Matter 设备：ESP32-S3 运行主固件（Matter 协议栈和 OpenThread 边界路由），ESP32-H2 运行 RCP，负责 802.15.4 射频。设备经 Wi-Fi 接入局域网，被 Matter 控制器配对后，对外暴露一个 Thread 边界路由器管理端点。

HA 集成不直接连设备，而是经 HA 的 Matter 集成和 matter-server，用 Matter 命令和属性读取管理 Thread 网络。HA 集成的内部设计见 [design-ha.md](design-ha.md)。

```
手机 ──BLE──┐
            ▼
HA 集成 ─ HA Matter 集成 ─ matter-server ──Wi-Fi/IPv6──► 设备（S3 主固件）
                                                          │ UART
                                                          ▼
                                                    RCP（H2）── Thread 网络
```

## 组成与职责

| 部分 | 位置 | 职责 |
| --- | --- | --- |
| 主固件 | `firmware/` | Matter 协议栈、Thread 边界路由管理、OpenThread 边界路由、BOOT 键处理、可选的调试 shell |
| RCP 固件 | 随主固件打包 | 运行在 H2 上的 802.15.4 射频协处理器；主固件启动时检查并刷写 |
| 配对信息配置 | `config/` | 设备标识、配对码、证书路径和调试开关的来源 |
| 生成脚本 | `scripts/gen_commissioning.py` | 校验配置，生成 factory 分区镜像、配对码清单和固件配置片段 |
| HA 集成 | `homeassistant/custom_components/thread_br/` | 见 [design-ha.md](design-ha.md) |
| 命令行工具 | `homeassistant/tools/` | 不经过 HA，直连 matter-server 创建网络或迁移信道，复用 HA 集成的纯逻辑模块 |
| 构建与依赖 | `Makefile`、`scripts/` | 准备依赖、编译、烧录、打包 HA 集成、运行测试 |
| 墨水屏插板 | `board/` | 插板 PCB 的生成脚本和嘉立创下单文件，见 `board/README.md` |
| 外壳 | `enclosure/` | 外壳的 OpenSCAD 源文件 |

主固件内部：

| 模块 | 职责 |
| --- | --- |
| `main.cpp` | 初始化 Wi-Fi、Matter 服务和 Thread 边界路由管理端点，挂接 factory 分区的数据提供者 |
| `DeviceCallbacks` | 在 IPv6 连通后初始化边界路由 |
| `Button`、`ButtonLogic` | `Button` 处理 GPIO 和定时器并执行动作；`ButtonLogic` 只做按键判断，不依赖 ESP-IDF，可在主机上单元测试 |
| `Display` | 自绘 200×200 一位色帧缓冲：文字用内置的 ASCII 点阵字体，二维码用 `qrcodegen` 生成；经 `esp_lcd_ssd1681` 刷新墨水屏，决定局部刷新还是全刷 |
| `DebugShell` | 仅调试构建存在，提供 OpenThread 命令行和任务栈查看 |

## 协作方式

**配对。** 手机经 BLE 配对设备，并把 Wi-Fi 凭证写入设备。设备入网后，手机经局域网 IPv6 重新连上设备完成配对。设备获得 IPv6 连通后，初始化边界路由。

**管理 Thread 网络。** 创建网络、迁移信道、采纳网络都由 HA 集成经 Matter 集成发给设备，设备把 dataset 交给 OpenThread 执行；状态由 HA 集成直接向设备读取。细节见 [design-ha.md](design-ha.md)。

**设备端操作。** BOOT 键短按时重开配对窗口，长按 5 秒触发出厂复位。这两个操作不经过 HA。

**状态显示。** 设备状态变化时，`Display` 更新墨水屏：版式见[状态显示对照表](#状态显示对照表)：一行状态标题，下方是 Wi-Fi 行、Thread 行和描述；状态为“等待配对”时只留一行描述，并在下方加配对二维码。状态不变时不刷新，屏幕保留上一次的内容；刷新后屏幕进入休眠。默认局部刷新，距上一次全刷满 10 分钟后，下一次刷新改为全刷；上电后的第一次刷新也是全刷。

**构建期数据流。**

```
config/device.yaml
config/device.local.yaml（不提交） ─► gen_commissioning.py ─┬─► out/factory_partition.bin ─► 烧录到 factory 分区
                                                           ├─► out/onboarding_codes.csv
                                                           └─► firmware/sdkconfig.device ─► 固件编译
```

## 关键接口

### 设备端 Matter 接口

设备在端点 1 暴露设备类型 `0x91`（Thread Border Router）。

| Cluster | 内容 |
| --- | --- |
| Thread Border Router Management `0x452` | 属性：BorderRouterName、BorderAgentID、ThreadVersion、InterfaceEnabled、ActiveDatasetTimestamp、PendingDatasetTimestamp。命令：GetActiveDatasetRequest、GetPendingDatasetRequest、SetActiveDatasetRequest（需在 fail-safe 保护下下发并提交；设备已有网络时被拒绝）、SetPendingDatasetRequest（不需要 fail-safe） |
| Thread Network Diagnostics `0x35` | 属性：Channel、RoutingRole、NetworkName、PanId、ExtendedPanId、NeighborTable、RouteTable、PartitionId、LeaderRouterId、ActiveNetworkFaultsList。没有命令 |

没有删除网络的命令。

### 配置文件

`config/device.yaml` 是提交的默认值，`config/device.local.yaml` 只写要覆盖的字段，不提交。

| 字段 | 说明 |
| --- | --- |
| `vendor_id`、`product_id` | VID/PID |
| `vendor_name`、`product_name`、`serial_number`、`hardware_version`、`hardware_version_string` | 设备信息，写入 factory 分区 |
| `discriminator`、`passcode` | 配对信息，决定配对二维码和手动配对码 |
| `debug_shell` | 是否编入调试 shell，发布版保持关闭 |
| `attestation` | 设备证明的 `dac_cert`、`dac_key`、`pai_cert`、`cd` 文件路径，以及 `mode`（取值 `test`、`custom`，目前只实现 `test`） |

生成脚本校验取值范围、禁用的配对码、拼错的字段名和证书文件是否存在。

### 生成产物

| 产物 | 内容 |
| --- | --- |
| `out/factory_partition.bin` | factory 分区镜像：配对数据、设备信息、证书 |
| `out/onboarding_codes.csv` | 配对二维码字符串和手动配对码，供外壳使用 |
| `firmware/sdkconfig.device` | 固件配置片段：调试 shell 开关、VID/PID、硬件版本 |

### 状态显示对照表

满足 [F-012](prd.md#f-012) 的对照表要求。文字为英文，使用内置的 ASCII 点阵字体，标题每行不超过 12 个字符，其余每行不超过 23 个字符。

除等待配对外，每个状态的屏幕都是同一版式：居中的大字标题，下方左对齐三行小字，依次是 Wi-Fi 行、Thread 行和描述。需要操作的状态，描述写用户要做的事。

- Wi-Fi 行写 `WiFi: ` 加名字，Thread 行写 `Thread: ` 加名字，取值见下表；`--` 表示还没轮到。
- 名字放不下时，截断并以 `..` 结尾。
- 屏幕直接显示 SSID 和 Thread 网络名，不做隐藏。

| 状态 | 标题 | Wi-Fi 行 | Thread 行 | 描述 | 含义 | 用户该做什么 |
| --- | --- | --- | --- | --- | --- | --- |
| 启动中 | `Starting` | `--` | `--` | `Please wait` | 设备刚上电，固件在初始化 | 只需等待 |
| 等待配对 | `Pairing` | 无 | 无 | `Scan with Matter app`（一行小字），下方显示配对二维码 | 配对窗口已打开，等待手机配对 | 需要操作：用手机扫二维码配对 |
| 等待配对（窗口已关） | `Not paired` | `--` | `--` | `Press BOOT to pair` | 设备还没有配对，配对窗口超时关闭了 | 需要操作：短按 BOOT 键重新打开配对窗口，屏幕随后变为上一行的外观 |
| Wi-Fi 连接中 | `Wi-Fi` | `Connecting` | `--` | `Please wait` | 正在连接已配置的 Wi-Fi | 只需等待 |
| 未建网 | `No Thread` | SSID | `None` | `Create in Matter app` | 设备还没有 Thread 网络 | 需要操作：在 Matter app 中创建或采纳 Thread 网络 |
| Thread 连接中 | `Thread` | SSID | 网络名 | `Joining network...` | 设备正在加入或建立 Thread 网络 | 只需等待 |
| 边界路由未就绪 | `Not ready` | SSID | 网络名 | `Router starting` | Thread 网络已有，边界路由还没起来 | 只需等待 |
| 全部正常 | `Ready` | SSID | 网络名 | `All OK` | Wi-Fi、Thread 网络和边界路由都正常 | 无需操作 |
| 严重故障 | `FAULT` | 已连接时是 SSID，否则 `--` | 已有网络时是网络名，否则 `--` | `Reboot, or hold BOOT 5s` | 固件检测到无法自行恢复的错误 | 需要处理：重启设备，仍不行就出厂复位 |

二维码内容是设备的 Matter 配对字符串，由固件按配对信息生成，位于标题和描述下方。

### 墨水屏插板

插板是自制的 PCB，决策见 [0009](adr/0009-eink-display.md)。屏幕的机械尺寸和引脚见[规格书](reference/waveshare-1.54inch-e-paper-v2-datasheet.pdf)，升压电路参考规格书第 1.6 节和 Waveshare 的[转接板原理图](reference/waveshare-1.54inch-e-paper-module-schematic.pdf)，开发板 J4 的信号见[原理图](reference/esp-thread-br-schematic-v1.3.pdf)，排针位置见[实物图](reference/esp-thread-br-board-front.webp)，开发板 3D 模型的获取方式和原理图版本说明见[参考资料](reference/README.md)。

| 项 | 内容 |
| --- | --- |
| 外形 | 48.5 × 40 mm，宽度不超出开发板的 51 mm |
| 连接 | 2×6 排母接 J4 的 1–12 脚，板子悬在开发板上方，元件面朝下 |
| 屏幕 | 粘在朝上的一面；FPC 从靠 USB 口一侧的板边折到元件面，插入板上的 FPC 座，板上不开孔 |
| 升压电路 | 电感升压加二极管电荷泵，产生屏需要的正负高压（PREVGH、PREVGL，目标约 ±20 V），参照 [Waveshare 转接板原理图](reference/waveshare-1.54inch-e-paper-module-schematic.pdf)；元件和仿真检查方法见 `board/README.md` |

固件用到的 GPIO（J4 引脚与屏 FPC 的完整对应见 `board/README.md`）：

| 信号 | GPIO | J4 脚 |
| --- | --- | --- |
| MOSI | GPIO15 | 5 |
| SCK | GPIO16 | 6 |
| CS | GPIO9 | 9 |
| DC | GPIO14 | 10 |
| RST | GPIO21 | 11 |
| BUSY | GPIO47 | 12 |

### 按键

BOOT 键接 GPIO0。短按重开配对窗口；持续按住 5 秒以上触发出厂复位。

## 数据

### 固件 flash 分区

| 分区 | 用途 |
| --- | --- |
| `nvs` | 运行时持久化数据，包括配对和 Thread 网络 |
| `otadata` | OTA 状态 |
| `phy_init` | 射频校准数据 |
| `ota_0`、`ota_1` | 主固件的两个镜像槽 |
| `fctry` | factory 分区，存放配对信息、设备信息和证书 |
| `rcp_fw` | 打包进主固件的 H2 RCP 镜像 |

## 相关决策

- [0001 固件方案](adr/0001-firmware.md)：硬件平台、固件基线、RCP 打包、配对信息的配置与 factory 分区。
- [0002 Matter 接入方案](adr/0002-matter.md)：Matter over Wi-Fi、BLE 配对、设备证书和 VID/PID。
- [0003 BOOT 键操作](adr/0003-boot-button.md)：短按和长按的含义。
- [0004 构建方式](adr/0004-build-system.md)：Makefile、依赖、Python 环境。
- [0005 Thread 网络管理方案](adr/0005-thread.md)：设备端接口的使用方式。
- [0006 HA 集成方式](adr/0006-ha-integration.md)、[0007 状态读取方式](adr/0007-state-polling.md)、[0008 Thread 凭证同步策略](adr/0008-credential-sync.md)：HA 集成的决策，见 [design-ha.md](design-ha.md)。
- [0009 用墨水屏插板显示设备状态](adr/0009-eink-display.md)：屏幕、插板和驱动的选型。
