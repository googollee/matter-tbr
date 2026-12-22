---
type: design
review: review.md#design
---

# matter-tbr 设计

## 概述

系统由两部分组成：运行在开发板上的固件，以及把配置变成可烧录产物的构建脚本。HA 一侧只用自带的功能。

固件让开发板同时成为 Thread 边界路由器和 Matter 设备：ESP32-S3 运行主固件（Matter 协议栈、OpenThread 边界路由和 REST 服务），ESP32-H2 运行 RCP，负责 802.15.4 射频。设备经 Wi-Fi 接入局域网，HA 的 OpenThread Border Router 集成经 REST API 管理 Thread 网络，决策见 [0010](adr/0010-openthread-rest.md)。

```
手机 ──BLE（仅配对）──► 设备（S3 主固件）◄──Wi-Fi：Matter── matter-server
                          ▲          │ UART
HA OTBR 集成 ──Wi-Fi：HTTP┘          ▼
                                   RCP（H2）── Thread 网络
```

## 组成与职责

| 部分 | 位置 | 职责 |
| --- | --- | --- |
| 主固件 | `firmware/` | Matter 协议栈、Thread 边界路由管理、OpenThread 边界路由、REST 服务、BOOT 键处理、可选的调试 shell |
| RCP 固件 | 随主固件打包 | 运行在 H2 上的 802.15.4 射频协处理器；主固件启动时检查并刷写 |
| 配对信息配置 | `config/` | 设备标识、配对码、证书路径和调试开关的来源 |
| 生成脚本 | `scripts/gen_commissioning.py` | 校验配置，生成 factory 分区镜像、配对码清单和固件配置片段 |
| 构建与依赖 | `Makefile`、`scripts/` | 准备依赖、编译、烧录、运行测试，手动编译和排查方法见[开发说明](development.md) |
| 墨水屏插板 | `board/` | 插板 PCB 的生成脚本和嘉立创下单文件，设计见[墨水屏插板设计](design-board.md) |
| 外壳 | `enclosure/` | 外壳的 OpenSCAD 源文件和装入核对脚本，设计见[外壳设计](design-enclosure.md) |

主固件内部：

| 模块 | 职责 |
| --- | --- |
| `main.cpp` | 初始化 Wi-Fi、Matter 服务和 Thread 边界路由管理端点，挂接 factory 分区的数据提供者 |
| `DeviceCallbacks` | 在 IPv6 连通后初始化边界路由 |
| `BorderRouterDelegate` | 在 SDK 的 Thread 边界路由管理实现上限定 Dataset 回滚的范围 |
| REST 服务 | 上游 `esp_ot_br_server` 组件，在端口 80 提供 REST API 和网页界面 |
| `Button`、`ButtonLogic` | `Button` 处理 GPIO 和定时器并执行动作；`ButtonLogic` 只做按键判断，不依赖 ESP-IDF，可在主机上单元测试 |
| `Display` | 自绘 200×200 一位色帧缓冲：文字用内置的 ASCII 点阵字体，二维码用 `qrcodegen` 生成；经 `esp_lcd_ssd1681` 刷新墨水屏，决定局部刷新还是全刷 |
| `BootReason`、`ResetReasonLogic` | `BootReason` 在启动时打印复位原因，并替换平台的诊断数据提供者以补全 BootReason 的取值；`ResetReasonLogic` 只做复位原因的映射，不依赖 ESP-IDF 和 Matter，可在主机上单元测试 |
| `DebugShell` | 仅调试构建存在，提供 OpenThread 命令行和任务栈查看 |

## 协作方式

**配对。** 手机经 BLE 配对设备，并把 Wi-Fi 凭证写入设备。设备入网后，手机经局域网 IPv6 重新连上设备完成配对。设备获得 IPv6 连通后，初始化边界路由。

**管理 Thread 网络。** 用户在 HA 中添加 OpenThread Border Router 集成时填写设备地址。之后建网、加入网络、迁移信道都由 HA 经 REST API 发给设备，设备交给 OpenThread 执行；凭证由 HA 从设备读取。

**网络的保留与回滚。** Thread 网络保存在设备上，重启后保留。经 Matter 下发的 Dataset 在提交前遇到 fail-safe 超时或重启时回滚；回滚只针对这一次下发，经 REST API 建立的网络不受影响，原因见 [0010](adr/0010-openthread-rest.md)。

**设备端操作。** BOOT 键短按时重开配对窗口，长按 5 秒触发出厂复位。这两个操作不经过 HA。

**状态显示。** 设备状态或屏幕上显示的内容变化时，`Display` 经 SPI 更新[墨水屏插板](design-board.md)上的屏幕，版式见[状态显示对照表](#状态显示对照表)。内容不变时不刷新，屏幕保留上一次的内容；刷新后屏幕进入休眠。默认局部刷新，距上一次全刷满 10 分钟后，下一次刷新改为全刷；上电后的第一次刷新也是全刷。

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
| General Diagnostics `0x33` | 属性 BootReason 的取值见[启动原因](#启动原因)，其余属性由 SDK 提供 |
| Thread Network Diagnostics `0x35` | 属性：Channel、RoutingRole、NetworkName、PanId、ExtendedPanId、NeighborTable、RouteTable、PartitionId、LeaderRouterId、ActiveNetworkFaultsList。没有命令 |

没有删除网络的命令。

### 设备端 REST API

`http://<设备地址>:80`，与 `ot-br-posix` 的 REST API 兼容，没有认证。HA 用到的部分：

| 路径 | 用途 |
| --- | --- |
| `/node`、`/node/state` | 节点信息、启停 Thread |
| `/node/dataset/active`、`/node/dataset/pending` | 读写 Active、Pending Dataset |
| `/node/ba-id`、`/node/ext-address`、`/node/coprocessor/version` | 设备标识和 RCP 版本 |
| `/api/actions` | HA 据此判断 JSON 键名格式 |

### 配置文件

`config/device.yaml` 是提交的默认值，`config/device.local.yaml` 只写要覆盖的字段，不提交。

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `vendor_id`、`product_id` | `0xFFF1`、`0x8000` | 测试 VID/PID；正式 VID 需加入 CSA |
| `vendor_name`、`product_name`、`serial_number` | `TEST_VENDOR`、`Thread BR`、`TEST_SN` | 设备信息，写入 factory 分区 |
| `hardware_version`、`hardware_version_string` | `0`、`TEST_VERSION` | 设备信息，写入 factory 分区 |
| `discriminator` | `3840` | 配对信息，取值 0–4095 |
| `passcode` | `20202021` | 配对信息，取值 1–99999998，不能是 `11111111` 等规范禁用值 |
| `debug_shell` | `false` | 是否编入调试 shell，发布版保持关闭 |
| `attestation` | `mode: test` | 设备证明的 `dac_cert`、`dac_key`、`pai_cert`、`cd` 文件路径，以及 `mode`（取值 `test`、`custom`，目前只实现 `test`） |

`discriminator` 和 `passcode` 决定配对二维码和手动配对码。生成脚本校验取值范围、禁用的配对码、拼错的字段名和证书文件是否存在；默认配置下还核对生成的二维码字符串和手动配对码是否为已知值。

### 生成产物

| 产物 | 内容 |
| --- | --- |
| `out/factory_partition.bin` | factory 分区镜像：配对数据、设备信息、证书 |
| `out/onboarding_codes.csv` | 配对二维码字符串和手动配对码 |
| `firmware/sdkconfig.device` | 固件配置片段：调试 shell 开关、VID/PID、硬件版本 |

### 状态显示对照表

满足 [F-012](prd.md#f-012) 的对照表要求。文字为英文，使用内置的 ASCII 点阵字体，标题每行不超过 12 个字符，其余每行不超过 23 个字符。

除等待配对外，每个状态的屏幕都是同一版式：居中的大字标题，下方是左对齐的小字，依次是 Wi-Fi 行、IP 行、Thread 行和描述。需要操作的状态，描述写用户要做的事。

- Wi-Fi 行写 `WiFi: ` 加名字，Thread 行写 `Thread: ` 加名字，取值见下表；`--` 表示还没轮到。
- 名字放不下时，截断并以 `..` 结尾。
- IP 行显示设备在 Wi-Fi 接口上的一个地址，供[添加到 HA](prd.md#f-014) 时填写；二维码版式（Pairing）以外的状态都有这一行。
  - 有 IPv4 地址时显示 `IP: ` 加 IPv4 地址。
  - 没有 IPv4、有 IPv6 地址时显示 IPv6 地址，不带 `IP: ` 前缀，完整显示不截断：超过 23 个字符时分两行，在冒号后断开。IPv6 地址优先取唯一本地地址，其次全局地址，最后是链路本地地址；不显示 Thread 接口的地址。
  - 两者都没有时显示 `IP: --`。
  - 未建网状态例外：只有 IPv6 地址时，上方多一行单独的 `IP:`，地址的分行规则同上，最多六行小字，仍能放进屏幕；有 IPv4 或没有地址时与上面相同。
  - 未建网状态的描述里，`IP` 指上方显示的地址；地址是 IPv6 时，要自己加方括号。没有地址时描述照常显示。
- 屏幕直接显示 SSID 和 Thread 网络名，不做隐藏。

| 状态 | 标题 | Wi-Fi 行 | Thread 行 | 描述 | 含义 | 用户该做什么 |
| --- | --- | --- | --- | --- | --- | --- |
| 启动中 | `Starting` | `--` | `--` | `Please wait` | 设备刚上电，固件在初始化 | 只需等待 |
| 等待配对 | `Pairing` | 无 | 无 | `Scan with HA app`（一行小字），下方显示配对二维码 | 配对窗口已打开，等待手机配对 | 需要操作：用手机扫二维码配对 |
| 等待配对（窗口已关） | `Not paired` | `--` | `--` | `Press BOOT to pair` | 设备还没有配对，配对窗口超时关闭了 | 需要操作：短按 BOOT 键重新打开配对窗口，屏幕随后变为上一行的外观 |
| Wi-Fi 连接中 | `Wi-Fi` | `Connecting` | `--` | `Please wait` | 正在连接已配置的 Wi-Fi | 只需等待 |
| 未建网 | `No Thread` | SSID | 无此行 | `Add OTBR(http://IP)`，下一行 `in HA` | 设备还没有 Thread 网络 | 需要操作：在 HA 中添加 OpenThread Border Router 集成 |
| Thread 连接中 | `Thread` | SSID | 网络名 | `Joining network...` | 设备正在加入或建立 Thread 网络 | 只需等待 |
| 边界路由未就绪 | `Not ready` | SSID | 网络名 | `Router starting` | Thread 网络已有，边界路由还没起来 | 只需等待 |
| 全部正常 | `Ready` | SSID | 网络名 | `All OK` | Wi-Fi、Thread 网络和边界路由都正常 | 无需操作 |
| 严重故障 | `FAULT` | 已连接时是 SSID，否则 `--` | 已有网络时是网络名，否则 `--` | `Reboot, or hold BOOT 5s`，下一行 `Error: <原因>`，原因见下 | 固件检测到无法自行恢复的错误 | 需要处理：重启设备，仍不行就出厂复位 |

二维码内容是设备的 Matter 配对字符串，由固件按配对信息生成，位于标题和描述下方。配对字符串生成失败、没有二维码可显示时，设备进入严重故障状态。

严重故障状态的 `Error:` 行写第一个报告的原因，之后的不覆盖：

| 原因 | 含义 |
| --- | --- |
| `NVS` | 非易失存储初始化失败 |
| `EVENT LOOP` | 系统事件循环创建失败 |
| `WIFI` | Wi-Fi 协议栈初始化失败 |
| `WEB SERVER` | 边界路由的 REST 服务没有启动，Matter 仍可用 |
| `MATTER INIT` | Matter 设备管理器初始化失败 |
| `SERVER START` | Matter 服务的启动没有排上 |
| `TBR MGMT` | Thread 边界路由管理 cluster 初始化失败，Matter 其余部分仍可用 |
| `BORDER ROUTER` | 边界路由初始化失败 |
| `QR CODE` | 配对二维码生成失败 |

### 按键

BOOT 键接 GPIO0。短按重开配对窗口；持续按住 5 秒以上触发出厂复位。Matter 服务初始化完成之前（包括启动中途失败），长按直接擦除 `nvs` 分区并重启，短按无效。

### 启动原因

设备启动时在日志里打印 ESP-IDF 的复位原因，用于排查重启。Matter 的 General Diagnostics 属性 BootReason 先取平台层的结果，平台层没有给出取值（Unspecified）时，按下表由复位原因补全；平台层已有的映射与下表一致。Matter 的取值里没有“崩溃”，崩溃类复位归入软件看门狗复位，要区分具体原因以日志为准。

| ESP-IDF 复位原因 | BootReason |
| --- | --- |
| `POWERON`、`EXT` | PowerOnReboot |
| `BROWNOUT`、`PWR_GLITCH` | BrownOutReset |
| `SW`、`USB` | SoftwareReset |
| `PANIC`、`INT_WDT`、`TASK_WDT`、`CPU_LOCKUP` | SoftwareWatchdogReset |
| `WDT` | HardwareWatchdogReset |
| `UNKNOWN`、`DEEPSLEEP`、`SDIO`、`JTAG`、`EFUSE` | Unspecified |

OTA 升级后的首次启动，平台层报告 SoftwareUpdateCompleted，不走上表。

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
| `web_storage` | REST 服务组件的网页文件 |

任务栈、内存和 flash 的实测占用见[固件资源占用](firmware-resources.md)。

## 相关决策

- [0001 固件方案](adr/0001-firmware.md)：硬件平台、固件基线、RCP 打包、配对信息的配置与 factory 分区。
- [0002 Matter 接入方案](adr/0002-matter.md)：Matter over Wi-Fi、BLE 配对、设备证书和 VID/PID。
- [0003 BOOT 键操作](adr/0003-boot-button.md)：短按和长按的含义。
- [0004 构建方式](adr/0004-build-system.md)：Makefile、依赖、Python 环境。
- [0009 用墨水屏插板显示设备状态](adr/0009-eink-display.md)：屏幕、插板和驱动的选型。
- [0010 用 OpenThread Border Router REST API 接入 HA](adr/0010-openthread-rest.md)：Thread 网络的管理方式。
- [0011 外壳](adr/0011-enclosure.md)：外壳形态、分型方式、按钮、插板的固定方式。
