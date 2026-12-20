# matter-tbr

[![test](https://github.com/googollee/matter-tbr/actions/workflows/test.yml/badge.svg)](https://github.com/googollee/matter-tbr/actions/workflows/test.yml)

基于 ESP Thread Border Router v1.2 开发板（ESP32-S3 + ESP32-H2）的 **Matter Thread Border Router** 固件，用 Home Assistant 自带的 OpenThread Border Router 集成管理。

板子烧录固件后，同时是：

- **Thread Border Router**：Thread ↔ Wi-Fi/IP 桥接，转发和广播 Thread 网络。
- **Matter-over-Wi-Fi 设备**：实现 Matter 1.3 的 Thread Border Router Management cluster，可被 Home Assistant（matter-server）等 Matter 控制器配对，并通过该 cluster 接收 Thread 网络的 Operational Dataset。

它**不承担 Matter Controller 角色**。

Thread 网络经固件提供的 REST API 管理，不需要安装自定义集成。

> 本项目不是 Matter 认证产品。使用 Matter SDK 不代表可以标称“Matter 兼容”或“已认证”；Matter 商标和 logo 归 CSA 联盟所有。

## 目录

- [快速开始](#快速开始)
- [日常操作](#日常操作)
- [配置](#配置)
- [调试 shell](#调试-shell)
- [使用须知](#使用须知)
- [硬件](#硬件)

## 快速开始

从零到板子进入 Home Assistant，共四步：编译、烧录、配对、添加边界路由器。

### 1. 编译

需要 Python 3.14.2 或更高版本（macOS：`brew install python@3.14`）。

```bash
make build
```

`make build` 依次完成：准备依赖（下载 ESP-IDF 与 Matter SDK 到 `.deps/`、创建 `.venv/`、Matter bootstrap、Apple Silicon 修复）→ 编译 ESP32-H2 的 RCP 固件 → 根据 `config/` 生成配对数据 → 编译 ESP32-S3 主固件。每一步都可重复执行，已完成的会跳过。RCP 镜像会打包进主固件，首次启动时版本不同会自动刷给 H2，不用单独烧。

产物在 `firmware/build/`（固件）和 `out/`（factory 分区镜像、配对码）。

| 命令 | 作用 |
| --- | --- |
| `make help` | 列出所有命令 |
| `make build`（同 `make firmware`） | 编译完整固件 |
| `make deps` | 只准备依赖，不编译 |
| `make venv` | 只准备项目脚本用的 `.venv/` |
| `make config` | 只根据 `config/` 生成 `out/` 和 `firmware/sdkconfig.device` |
| `make rcp` | 只编译 RCP |
| `make flash PORT=...` | 烧录主固件和 factory 分区 |
| `make flash-factory PORT=...` | 只烧录 factory 分区 |
| `make enclosure` | 用 `config/`（含 `device.local.yaml`）的配对码渲染外壳，生成 `out/enclosure/base.stl` 和 `lid.stl`，见 [enclosure/README.md](enclosure/README.md)；需要 OpenSCAD（`OPENSCAD=路径` 可指定），不需要 SDK |
| `make board` | 生成墨水屏插板的 KiCad 工程和嘉立创下单文件（Gerber、BOM、CPL）到 `out/board/`，见 [board/README.md](board/README.md)；需要 `kicad-cli`（KiCad 9 以上），不需要 SDK，第一次自动布线要 1–10 分钟 |
| `make board-sim` | 重新生成插板并仿真升压电路，按判据检查；在 `make board` 的要求之外还需要 `ngspice` |
| `make fw-test` | 固件逻辑（按键、状态显示）的主机端单元测试，不需要 ESP-IDF |
| `make clean` | 删除 `firmware/` 和 RCP 目录下的 `build/`、`managed_components/`、`sdkconfig`、`sdkconfig.old`，以及 `firmware/sdkconfig.device`、`out/`；不动 `.deps/` 和 `.venv/` |

要点：

- 固件基于 Matter SDK 的 `thread-br-app`。esp-thread-br 仓库的 `basic_thread_border_router` 不含 Matter 协议栈，不能用。
- `make clean` 会删除 `firmware/sdkconfig`。要保留的编译选项写进 `firmware/sdkconfig.defaults`，调试开关写进 `config/device.local.yaml`。
- `sdkconfig.defaults` 或 `config/` 变化后，`make build` 会自动重新生成 `firmware/sdkconfig`，并触发一次全量重编（约 8 分钟）。
- ESP-IDF 的虚拟环境按安装时的 `python3` 版本命名。`export.sh` 报 “Python virtual environment … not found” 时，说明当前 shell 的 `python3` 与安装时不是同一个版本，调整 PATH 使二者一致。

#### Apple Silicon 的两处修复

`make build` 自动运行 `scripts/fix_on_mac.sh` 进行修复

- **zap-cli**：Matter SDK 会给所有 arm64 Mac 装 x86_64 版 zap-cli，直接编译报 `Bad CPU type in executable: 'zap-cli'`。脚本用官方原生 arm64 包替换。
- **cryptography / pyo3 冲突**：Pigweed 自带 Python 的 `sys.version` 带 `+chromium.29` 之类后缀，与 `cryptography` 43.0.0 不兼容，编译证书包时报 `Python version string has too many parts`。脚本把它降到 `cryptography==41.0.7`。

#### 手动编译命令（排查问题时用）

必须先 source ESP-IDF，再 source Matter 环境，顺序不能反：

```bash
# RCP（ESP32-H2）
(. .deps/esp-idf/export.sh && cd .deps/esp-idf/examples/openthread/ot_rcp \
  && idf.py set-target esp32h2 && idf.py build)

# 主固件（ESP32-S3），需先运行 .venv/bin/python scripts/gen_commissioning.py
. .deps/esp-idf/export.sh
cd .deps/connectedhomeip && . scripts/activate.sh   # 要在 SDK 目录里 source，否则会报 pathspec 错误
cd ../../firmware
idf.py set-target esp32s3
idf.py build
```

### 2. 烧录

USB 接 **S3 口**，用 `ls /dev/cu.usbmodem*` 确认串口：

```bash
make flash PORT=/dev/cu.usbmodemXXXXXXXX
```

它烧录主固件（含 RCP），再把 `out/factory_partition.bin` 写入 `fctry` 分区。

`fctry` 分区存着配对信息和证书，为空或损坏时设备无法配对。`idf.py erase-flash` 会把它擦掉，之后要重新 `make flash-factory`；单独的 `idf.py flash` 不会写这个分区。

### 3. 配对

默认（测试）配置的配对信息固定：

- QR 码: `MT:Y.K9042C00KA0648G00`
- 手动配对码: `34970112332`

改过 `config/device.local.yaml` 的话，值在开机日志和 `out/onboarding_codes.csv` 里：

```bash
idf.py -p /dev/cu.usbmodemXXXXXXXX monitor
```

```
chip[SVR]: SetupQRCode: [MT:Y.K9042C00KA0648G00]
chip[SVR]: Manual pairing code: [34970112332]
```

在 Home Assistant 手机 App 里添加 Matter 设备，扫 QR 或输入手动配对码。配对后 matter-server 里该节点的 `endpoint#1` 类型是 `ThreadBorderRouter (0x91)`。

- **手机必须连在 Border Router / matter-server 所在的网络（同一个 VLAN）。**
  - BLE 阶段的 commissioner 是手机；设备入网后，手机要经局域网 IPv6 重新连上设备发 `CommissioningComplete`。
  - 手机在别的网段时，BLE 和凭证下发都成功，最后报 pairing fail。
- matter-server 通常没有蓝牙硬件，BLE 配对只能在设备附近用手机完成。
- Wi-Fi 凭证在配对时由手机经 Matter 写入设备，不在固件配置里。

### 4. 添加边界路由器

在 Home Assistant 里添加 **OpenThread Border Router** 集成，URL 填 `http://<设备IP>:80`。设备 IP 显示在墨水屏上（没有墨水屏时在路由器后台查），建议在路由器上给它保留固定地址。IPv6 地址要加方括号，如 `http://[fd00::1]:80`。

设备上还没有 Thread 网络时，添加集成会自动处理：HA 有首选 Thread 网络就加入它，否则新建一个。

在 HA 里点“将凭据发送至手机”前，手机要连到和设备相同的网段。手机在自己的网络里发现不了边界路由器时，会报 `Thread network credentials does not match with any of the active thread networks around`。HA 能看到路由器不代表手机能看到：两者可能在不同网段（如设备在单独的 IoT Wi-Fi 上）。存好后手机可以切回原来的网络。

## 日常操作

- 换信道、让设备改用首选 Thread 网络
  - 在 HA 的 Thread 面板里操作。改用首选网络只迁这一台设备，原网络里的其他设备不跟随
- 查看状态
  - 看墨水屏
- 重开配对窗口
  - 短按 BOOT 键
- 出厂复位（清 Wi-Fi、Thread、配对）
  - 长按 BOOT 键 ≥ 5 秒
- 只清除 Thread 网络（保留配对）
  - 串口 `matter otcli factoryreset`（需要 `debug_shell` 构建）
- 换配对码、VID/PID 等
  - 改 `config/device.local.yaml`，`make build` 后 `make flash`

HA 里的“重置边界路由器”会报错 `Failed to call OTBR API`：设备收到请求后会重启，HA 紧接着的建网请求发不出去。重启后删除集成再重新添加。

### BOOT 键（GPIO0）

- 短按：重新打开配对窗口（重复短按不报错）。
- 长按 ≥ 5 秒：出厂复位，清空 Wi-Fi、Thread、配对信息并重启。

## 配置

配对信息和调试开关由 `config/` 统一管理，其余编译选项用 `firmware/sdkconfig.defaults` 的固定值。

```
config/device.yaml           默认值（SDK 测试值，产品名为 Thread BR；提交）
config/device.local.yaml     本机实际值（不提交，只写要覆盖的字段）
        │
scripts/gen_commissioning.py        （make build / make config 自动运行）
        ├─→ out/factory_partition.bin    factory 分区镜像（passcode 校验数据、discriminator、VID/PID、设备信息、证书）
        ├─→ out/onboarding_codes.csv     QR 配对串与手动配对码，供外壳使用
        └─→ firmware/sdkconfig.device    编译选项片段（调试 shell、VID/PID）
```

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `vendor_id` / `product_id` | `0xFFF1` / `0x8000` | 测试 VID/PID；正式 VID 需加入 CSA |
| `vendor_name` / `product_name` / `serial_number` | `TEST_VENDOR` / `Thread BR` / `TEST_SN` | 设备信息，写入 factory 分区 |
| `hardware_version` / `hardware_version_string` | `0` / `TEST_VERSION` | 同上 |
| `discriminator` | `3840` | 0-4095 |
| `passcode` | `20202021` | 1-99999998，不能是 `11111111` 等规范禁用值 |
| `debug_shell` | `false` | 打开串口 shell，发布版保持 `false`，见 [调试 shell](#调试-shell) |
| `attestation.mode` | `test` | `test` 使用 `config/attestation/test/` 的证书；`custom` 属阶段 2，未实现 |

在 `config/device.local.yaml` 里只写要改的字段：

```yaml
discriminator: 1234
debug_shell: true
```

然后 `make build`、`make flash PORT=...`。脚本会校验输入（范围、禁用 passcode、拼错的字段名、证书文件是否存在），默认配置下还会核对生成的 QR 与手动码必须是已知值。

### 测试证书

`config/attestation/test/` 里的 DAC、PAI、CD 是 Matter SDK 示例固件编译进代码的那一套（“Matter Dev”链），由 `scripts/extract_test_attestation.py` 从 SDK 源码提取并离线校验（DAC 私钥与公钥匹配、DAC 由该 PAI 签发、CD 含 VID/PID）。升级 `MATTER_COMMIT` 后重新运行该脚本，用 `diff` 看证书有无变化。

这套证书在 SDK 中公开，**仅限开发测试**，所有使用它的设备配对码和证书都相同。它不是 SDK `credentials/test/attestation/` 里的 “Matter Test” 链。

### 使用自己的证书

把 `config/device.yaml`（或 `device.local.yaml`）里 `attestation` 的四个文件路径改为自己的证书文件即可，来源不限。注意：

- 自签的 PAA 不被手机和控制器默认信任，配对时可能提示“未认证设备”；matter-server 需把自己的 PAA 放进 `--paa-root-cert-dir`。
- PAA 私钥是“根”，泄露可被伪造设备，丢失则整套重做，务必本地备份。
- factory 分区里的私钥是明文；未启用 flash encryption 时，物理拿到板子可读出。

## 调试 shell

在 `config/device.local.yaml` 设 `debug_shell: true`，重新 `make build` 并烧录。串口 console 里会多出：

| 命令 | 作用 |
| --- | --- |
| `matter otcli <命令>` | OpenThread 命令行，如 `state`、`ifconfig`、`dataset active -x`、`factoryreset`、`dataset pskc -p` |
| `matter tasks` | 列出各 FreeRTOS 任务的状态与栈剩余（`vTaskList`），用来判断栈够不够 |

同时启用 FreeRTOS 任务统计选项。**发布版保持 `false`**，这些都不会编进去。

读栈水位的注意点：水位只减不增、重启归零，要在做完想测的操作之后再读；读数只覆盖当时走过的路径。

串口用法：

- 每次打开 `idf.py monitor` 都会复位板子，配对过程中不要随便连。
- `idf.py monitor` 需要交互式 TTY；脚本里用 `pyserial` 直接读串口（S3 走 USB-Serial/JTAG，波特率被忽略）。要连开机日志一起看，需模拟 `idf_monitor` 的复位序列（`setDTR(False); setRTS(True)` → `setDTR(True); setRTS(False)` → `setDTR(False)`）；只 `cat` 串口不会复位，读不到复位前的日志。

## 使用须知

- **REST API 和网页界面没有认证**：局域网内能访问设备 80 端口的任何人都能读出 Thread 网络密钥，修改或清除网络。接口还允许任意来源的跨域请求（`Access-Control-Allow-Origin: *`），所以在能访问设备的电脑或手机上打开的任意网页，也可能读出密钥或清除网络；有些浏览器会拦截这类访问，但不能依赖。只在可信网络里使用，最好把设备放在单独的网段。
- **固件开着 `TestEventTrigger`，用 SDK 的公开默认 enable key**（`00112233445566778899aabbccddeeff`）。固件没有注册自己的触发器，影响有限；**发布前应关掉或换 key**。

## 硬件

| 部分 | 说明 |
| --- | --- |
| 开发板 | ESP Thread Border Router v1.2：ESP32-S3-WROOM-1（主控，N8R2：8 MB Flash / 2 MB PSRAM）+ ESP32-H2-MINI-1（802.15.4 RCP） |
| 烧录口 | 两个 USB-C：**S3 口**用于烧录和运行主程序；H2 口仅在单独调试 RCP 时用 |
| 按键 | BOOT 键（GPIO0，S3 侧），见 [BOOT 键](#boot-键gpio0) |
| 指示灯 | 板载红灯是电源指示灯，没接 GPIO，软件无法控制；状态显示在外接的墨水屏插板上，见 [board/README.md](board/README.md) |

macOS 下两个口各自出现 `/dev/cu.usbmodemXXXXXXXX`；同一个物理口路径不变，换口后用 `ls /dev/cu.usbmodem*` 重新确认。原理图（Espressif 提供）不随仓库分发，请自行放入 `docs/reference/`。

需求、设计和决策见 [docs/](docs/)。

## 许可证

[Apache License 2.0](LICENSE)。`firmware/` 中部分文件源自 Matter SDK `examples/thread-br-app/esp32`（Copyright Project CHIP Authors, Apache-2.0），修改过的文件带有 “Modified by” 声明；详见 [NOTICE](NOTICE)。
