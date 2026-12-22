# matter-tbr

[![test](https://github.com/googollee/matter-tbr/actions/workflows/test.yml/badge.svg)](https://github.com/googollee/matter-tbr/actions/workflows/test.yml)

基于 ESP Thread Border Router v1.2 开发板（ESP32-S3 + ESP32-H2）的 **Matter Thread Border Router** 固件，用 Home Assistant 自带的 OpenThread Border Router 集成管理，不需要安装自定义集成。

> 本项目不是 Matter 认证产品。使用 Matter SDK 不代表可以标称“Matter 兼容”或“已认证”；Matter 商标和 logo 归 CSA 联盟所有。

## 目录

- [快速开始](#快速开始)
- [日常操作](#日常操作)
- [配置](#配置)
- [使用须知](#使用须知)
- [硬件](#硬件)
- [文档](#文档)

## 快速开始

从零到板子进入 Home Assistant，共四步：编译、烧录、配对、添加边界路由器。

### 1. 编译

需要 Python 3.14.2 或更高版本（macOS：`brew install python@3.14`）。

```bash
make build
```

`make build` 完成全部编译，可重复执行，已完成的步骤会跳过；不用单独烧录 H2。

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
| `make board` | 生成墨水屏插板的 KiCad 工程和嘉立创下单文件（Gerber、BOM、CPL）到 `out/board/`，见[插板设计](docs/design-board.md)；需要 `kicad-cli`（KiCad 9 以上），不需要 SDK，第一次自动布线要 1–10 分钟 |
| `make board-sim` | 重新生成插板并仿真升压电路，按判据检查；在 `make board` 的要求之外还需要 `ngspice` |
| `make enclosure` | 生成外壳的前壳、后壳和按钮小柱的 STL 和 3MF 到 `out/enclosure/`，见[外壳设计](docs/design-enclosure.md)；需要 `openscad`，不需要 SDK |
| `make enclosure-check` | 核对外壳与开发板的干涉和插板装入；需要 `openscad` |
| `make fw-test` | 固件逻辑（按键、状态显示）的主机端单元测试，不需要 ESP-IDF |
| `make clean` | 删除 `firmware/` 和 RCP 目录下的 `build/`、`managed_components/`、`sdkconfig`、`sdkconfig.old`，以及 `firmware/sdkconfig.device`、`out/`；不动 `.deps/` 和 `.venv/` |

构建步骤、手动编译和常见问题见[开发说明](docs/development.md)。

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

在 Home Assistant 里添加 **OpenThread Border Router** 集成，URL 填 `http://<device-ip>:80`。设备 IP 显示在墨水屏上（没有墨水屏时在路由器后台查），建议在路由器上给它保留固定地址。IPv6 地址要加方括号，如 `http://[fd00::1]:80`。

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

## 配置

默认配置可直接使用。要改配对码、VID/PID 或打开调试 shell 时，在 `config/device.local.yaml`（不提交）里只写要覆盖的字段：

```yaml
discriminator: 1234
debug_shell: true
```

然后 `make build`、`make flash PORT=...`。全部字段和默认值见[设计文档的配置文件一节](docs/design.md#配置文件)；调试 shell 和自定义证书的用法见[开发说明](docs/development.md)。默认证书仅限开发测试。

## 使用须知

- **REST API 和网页界面没有认证**：局域网内能访问设备 80 端口的任何人都能读出 Thread 网络密钥，修改或清除网络。接口还允许任意来源的跨域请求（`Access-Control-Allow-Origin: *`），所以在能访问设备的电脑或手机上打开的任意网页，也可能读出密钥或清除网络；有些浏览器会拦截这类访问，但不能依赖。只在可信网络里使用，最好把设备放在单独的网段。
- **固件开着 `TestEventTrigger`，用 SDK 的公开默认 enable key**（`00112233445566778899aabbccddeeff`）。固件没有注册自己的触发器，影响有限；**发布前应关掉或换 key**。

## 硬件

| 部分 | 说明 |
| --- | --- |
| 开发板 | ESP Thread Border Router v1.2：ESP32-S3-WROOM-1（主控，N8R2：8 MB Flash / 2 MB PSRAM）+ ESP32-H2-MINI-1（802.15.4 RCP） |
| 烧录口 | 两个 USB-C：**S3 口**用于烧录和运行主程序；H2 口仅在单独调试 RCP 时用 |
| 按键 | BOOT 键（GPIO0，S3 侧），见 [日常操作](#日常操作) |
| 指示灯 | 板载红灯是电源指示灯，没接 GPIO，软件无法控制；状态显示在外接的墨水屏插板上，见[插板设计](docs/design-board.md) |

macOS 下两个口各自出现 `/dev/cu.usbmodemXXXXXXXX`；同一个物理口路径不变，换口后用 `ls /dev/cu.usbmodem*` 重新确认。原理图等硬件资料见[参考资料](docs/reference/README.md)。

## 文档

- [需求](docs/prd.md)
- [设计](docs/design.md)
- [开发说明](docs/development.md)
- [墨水屏插板设计](docs/design-board.md)
- [外壳设计](docs/design-enclosure.md)

## 许可证

[Apache License 2.0](LICENSE)。`firmware/` 中部分文件源自 Matter SDK `examples/thread-br-app/esp32`（Copyright Project CHIP Authors, Apache-2.0），修改过的文件带有 “Modified by” 声明；详见 [NOTICE](NOTICE)。
