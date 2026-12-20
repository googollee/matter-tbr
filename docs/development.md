# 开发说明

开发和排查问题时用到的操作说明。安装和日常使用见[项目 README](../README.md)，系统结构见[设计文档](design.md)。

## 构建

- `make build` 依次完成：准备依赖（下载 ESP-IDF 与 Matter SDK 到 `.deps/`、创建 `.venv/`、Matter bootstrap、Apple Silicon 修复）→ 编译 ESP32-H2 的 RCP 固件 → 根据 `config/` 生成配对数据 → 编译 ESP32-S3 主固件。已完成的步骤会跳过。
- 产物在 `firmware/build/`（固件）和 `out/`（factory 分区镜像、配对码）。
- `make clean` 会删除 `firmware/sdkconfig`。要保留的编译选项写进 `firmware/sdkconfig.defaults`，调试开关写进 `config/device.local.yaml`。
- `sdkconfig.defaults` 或 `config/` 变化后，`make build` 会自动重新生成 `firmware/sdkconfig`，并触发一次全量重编（约 8 分钟）。
- ESP-IDF 的虚拟环境按安装时的 `python3` 版本命名。`export.sh` 报 “Python virtual environment … not found” 时，说明当前 shell 的 `python3` 与安装时不是同一个版本，调整 PATH 使二者一致。

## Apple Silicon 的两处修复

`make build` 自动运行 `scripts/fix_on_mac.sh` 进行修复

- **zap-cli**：Matter SDK 会给所有 arm64 Mac 装 x86_64 版 zap-cli，直接编译报 `Bad CPU type in executable: 'zap-cli'`。脚本用官方原生 arm64 包替换。
- **cryptography / pyo3 冲突**：Pigweed 自带 Python 的 `sys.version` 带 `+chromium.29` 之类后缀，与 `cryptography` 43.0.0 不兼容，编译证书包时报 `Python version string has too many parts`。脚本把它降到 `cryptography==41.0.7`。

## 手动编译命令（排查问题时用）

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

## 测试证书

`config/attestation/test/` 里的 DAC（`dac_cert.der`、`dac_key.der`）、PAI（`pai_cert.der`）和 CD（`cd.der`）是 Matter SDK 示例固件编译进代码的那一套（“Matter Dev”链），由 `scripts/extract_test_attestation.py` 从 SDK 源码提取并离线校验（DAC 私钥与公钥匹配、DAC 由该 PAI 签发、CD 含 VID/PID）。升级 `MATTER_COMMIT` 后重新运行该脚本，用 `diff` 看证书有无变化。

不要手改这些文件。这套证书的 VID/PID 是 `0xFFF1` / `0x8000`，在 SDK 中公开，**仅限开发测试**，所有使用它的设备配对码和证书都相同。它不是 SDK `credentials/test/attestation/` 里的 “Matter Test” 链。

## 使用自己的证书

把 `config/device.yaml`（或 `device.local.yaml`）里 `attestation` 的四个文件路径改为自己的证书文件即可，来源不限。注意：

- 自签的 PAA 不被手机和控制器默认信任，配对时可能提示“未认证设备”；matter-server 需把自己的 PAA 放进 `--paa-root-cert-dir`。
- PAA 私钥是“根”，泄露可被伪造设备，丢失则整套重做，务必本地备份。
- factory 分区里的私钥是明文；未启用 flash encryption 时，物理拿到板子可读出。

## 调试 shell

在 `config/device.local.yaml` 设 `debug_shell: true`，重新 `make build` 并烧录。串口 console 里会多出：

| 命令 | 作用 |
| --- | --- |
| `matter otcli <cmd>` | OpenThread 命令行，如 `state`、`ifconfig`、`dataset active -x`、`factoryreset`、`dataset pskc -p` |
| `matter tasks` | 列出各 FreeRTOS 任务的状态与栈剩余（`vTaskList`），用来判断栈够不够 |

同时启用 FreeRTOS 任务统计选项。**发布版保持 `false`**，这些都不会编进去。

读栈水位的注意点：水位只减不增、重启归零，要在做完想测的操作之后再读；读数只覆盖当时走过的路径。

串口用法：

- 每次打开 `idf.py monitor` 都会复位板子，配对过程中不要随便连。
- `idf.py monitor` 需要交互式 TTY；脚本里用 `pyserial` 直接读串口（S3 走 USB-Serial/JTAG，波特率被忽略）。要连开机日志一起看，需模拟 `idf_monitor` 的复位序列（`setDTR(False); setRTS(True)` → `setDTR(True); setRTS(False)` → `setDTR(False)`）；只 `cat` 串口不会复位，读不到复位前的日志。
