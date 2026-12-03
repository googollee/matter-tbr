# thread_br：开发与测试说明

Home Assistant 自定义集成 `thread_br` 的开发方法、协议实现要点和固件侧资源占用。集成的设计见 `docs/design-ha.md`，使用方法（安装、操作、选项）见仓库根目录的 [README.md](../README.md)。

目标版本：HA 2026.9 及以后（要求 Python ≥ 3.14.2）。测试环境 `.venv` 装的是 2026.9.4，弃用警告是逐版本加的，所以另有按源码扫描的静态检查（见“开发与测试”）。

## 1. 协议要点

### matter-server（matter.js）的约定

- `device_command` 字段：`node_id`、`endpoint_id`、`cluster_id`、`command_name`、`payload`、`timed_request_timeout_ms`、`interaction_timeout_ms`。**字节字段用 base64**；十六进制会被静默当 base64 解码成乱码。
- 错误以 `{"error_code": 0, "details": "..."}` 返回。设备端明确拒绝的错误信息里带 `(code N)`。
- `send_command` 没有客户端超时，集成用 `asyncio.timeout` 自己包。
- 缓存里的 0x35 属性不会随设备更新（网络建好后仍是旧值或 Null），0x452 的 `ActiveDatasetTimestamp` 会被推送。**所以状态一律用 `read_attribute` 直读设备**。
- 空属性在 HA 客户端里是 `NullValue`，在 `read_attribute` 的 JSON 里是 `None`；直读后只需处理 `None`。

### Thread dataset

- Channel Mask TLV：信道 c 对应 32 位字的第 `31 - c` 位（11~26 → `001fffe0`）。OpenThread 命令行显示的 `0x07fff800` 是相反的约定，不要混用。
- PSKc：`python_otbr_api.pskc.compute_pskc(ext_pan_id, network_name, passphrase)`。
- 迁移信道 = 取当前 Active Dataset，换新信道，Active Timestamp 加 1 秒，附 Pending Timestamp 和 Delay Timer（毫秒，30~600 s），作为 Pending Dataset 提交。OpenThread 在计时到期时让整网同时切换。只有 Leader 才这样处理，因此集成只在 Leader 时放行。

## 2. 固件侧资源占用

### 任务栈

单位字节。“观测峰值”是 FreeRTOS 高水位（`matter tasks`），只覆盖测量时走过的路径。

| 任务 | 配置栈 | 观测峰值用量 | 说明 |
| --- | --- | --- | --- |
| `CHIP`（Matter 主任务） | 16384 | 创建网络、采纳网络（都是 `SetActiveDatasetRequest`）约 9270~9280；BLE 配对约 6730；开机恢复 + 迁移信道约 6420 | 默认 9216 在创建/采纳网络时溢出；`CONFIG_CHIP_TASK_STACK_SIZE` |
| `ot_task` | 10240 | 作为 Leader 创建网络并多次迁移约 5600~5770；**加入已有网络（child → router）约 6600** | 采纳后剩 3632 字节，余量约 35%；`CONFIG_THREAD_TASK_STACK_SIZE`（见下） |
| `Tmr Svc` | 3072 | 约 680~1560 | `CONFIG_FREERTOS_TIMER_TASK_STACK_DEPTH`；HA/matter-server 重启后曾观察到比平时多约 880 字节，原因未确认，故留 3072 |
| `tiT`（lwIP） | 3072 | 约 1860~2020 | |
| `mdns` | 4096 | 约 2130~2490 | |
| `wifi` | 6656 | 约 3320 | |
| `button` | 3072 | 约 800 | |
| `esp_timer` | 5120 | 约 570 | `CONFIG_ESP_TIMER_TASK_STACK_SIZE` |
| `ipc0` / `ipc1` | 1280 | 约 900 / 800 | |
| `IDLE0` / `IDLE1` | 1536 | 约 825 | |
| `sys_evt` | 7200 | — | `CONFIG_ESP_SYSTEM_EVENT_TASK_STACK_SIZE`；读到的剩余值大于该配置，实际栈可能更大 |
| `chip_cli`、`otcli_trans` | — | — | `otcli_trans` 仅 `debug_shell` 构建存在，剩余约 230 字节；跑过 `router table` 之类的表格命令后降到约 80（命令行任务，只在调试时运行） |

测量覆盖的负载：BLE 配对、创建网络、采纳网络（含 child → router 升级）、多次迁移信道、HA 每 30 秒读取、HA 与 matter-server 重启（会话重建）。**未覆盖**：OTA、有 Thread 子设备入网或经过本路由器的流量、整网迁移（采纳时设备已在另一个网络里）。`ESP_MAIN_TASK_STACK_SIZE` 为 5120（`app_main` 任务启动后退出）。

测量方法：用 `debug_shell: true` 构建（打开 `CONFIG_FREERTOS_USE_TRACE_FACILITY` 和 `CONFIG_FREERTOS_USE_STATS_FORMATTING_FUNCTIONS`），在做完要测的操作之后，串口执行 `matter tasks`。水位只减不增、重启归零。`DebugShell.cpp` 用 `vTaskList` 并逐行输出，因为 shell 的 `streamer_printf` 行缓冲约 256 字节，整表一次输出会被截断。

**`ot_task` 的余量。** 加入已有网络时，设备要做 MLE 附着、密钥派生和路由器升级，比自己当 Leader 创建网络多用约 800~1000 字节。采纳后的干净读数（复位后只执行 `matter tasks`，没有跑过其他 `otcli` 命令）：栈 8192 时剩 1596 字节（余量约 19.5%）；提到 10240 后同样的路径用量仍约 6600，剩 3632 字节（余量约 35%）。这条路径之外还没测过有 Thread 子设备入网、SRP/DNS-SD 注册或大量转发流量的情况，它们可能再增加用量，所以多留了这一档。代价是约 2.4 KB 内部 RAM（栈从内部堆分配，稳定运行时内部 RAM 空闲从约 105 KB 降到约 102.7 KB）。栈不在固件镜像里，不影响镜像大小和 OTA 分区。

### 堆与存储

| 项 | 数值 |
| --- | --- |
| 内部 RAM | 总计约 285~288 KB；开机刚完成约 66 KB 空闲，稳定运行（含 Wi-Fi、Thread 已入网）后约 103~120 KB 空闲 |
| PSRAM | 总计约 2.08 MB；空闲约 1.84~1.87 MB |
| Flash | 8 MB；`ota_0` / `ota_1` 各 2500 KB（当前 app 镜像约 1.76 MB）、`fctry` 24 KB（偏移 0x511000）、`rcp_fw` 640 KB（H2 的 RCP 镜像）、`nvs` 48 KB |

### HA 侧开销

每个边界路由器一个 Coordinator，每 30 秒一次 13 路径的 `read_attribute`，事件触发的刷新经 2 秒去抖合并；没有缓存大对象，凭证只在操作和同步时短暂在内存里。HA 进程内存没有专门测量。

## 3. 当前限制

- 迁移信道**无法取消**：Matter 的 TBR cluster 没有清除 Pending Dataset 的命令，提交后只能等延迟（最长 600 秒）到期生效，再迁回去。
- 采纳网络在设备已有别的网络时是整网迁移：旧网络里的所有设备一起走，不能取消，需要 Leader；改 PAN 的整网迁移没有在真实板子上验证。
- 迁移信道只在 Leader 时放行。网络里有 Thread 设备时全部设备是否都能跟上，没有专门测过。
- ZHA 信道读取在 HA 里只用假对象测试；接口 `get_zha_gateway(hass).state.network_info.channel` 在 HA 源码里存在。
- 修复页、选项页、中文文案没有自动化的端到端界面测试，只有单元/集成层面的测试。
- 服务只接受设备目标；`source_device` 同样是设备。

## 4. 开发与测试

```bash
# 环境由 scripts/setup.sh（make build / make deps）创建：.venv，Python >= 3.14.2，装有 HA 2026.9.4
# 单独准备：scripts/setup.sh；.venv 删除后重新运行即可重建
.venv/bin/python -m pytest homeassistant/tests -o asyncio_mode=auto
```

结果：全部通过（257 项）。

| 文件 | 内容 |
| --- | --- |
| `conftest.py` | 把 `thread_br` 目录登记为包 `thread_br_pkg`；提供 `ds/cr/ch/chg` 模块 fixture |
| `fakes.py` | `FakeBoard`（模拟设备的命令与状态；可配置 `SetActive` 成功、超时但已生效、超时未生效、错误、203，以及 `SetPending` 成功、被拒绝、收下但不切换）、`Clock`（虚拟时钟） |
| `test_dataset/create/change/channels/credentials.py` | 纯逻辑，含 Channel Mask 逐位校验、结果不明路径、确定拒绝路径 |
| `test_integration.py` | 在真实 HA 里加载集成：实体、操作、自动同步、Repairs、选项、设备注册 |
| `test_translations.py` | 两种语言键一致、代码用到的键存在 |
| `test_static_checks.py` | 按源码扫描已知的弃用用法（如 `DeviceEntry.config_entries`），与测试环境 HA 版本无关；发现新弃用用法就加进它的表里 |

测试环境注意点：真实 Matter 集成的卸载逻辑在 hass 拆除时会报错，所以用模块级 patch 夹具；`thread`、`zeroconf` 的 `async_setup` 在测试里 patch 掉；ZHA 用假条目并在退出时还原状态；等待操作完成用轮询并 `wait_background_tasks=True`，不要 `async_block_till_done`（它会等到被测流程结束）；虚拟时钟下的 sleep 需要 `await asyncio.sleep(0)` 让出控制权。

关键保护逻辑都有对应的反向验证（故意破坏逻辑，确认测试会失败），例如：busy 期间跳过自动同步和修复提示、确定拒绝不轮询、Channel Mask 位序、弃用用法扫描。

### 命令行工具

`tools/create_network.py` 和 `tools/change_channel.py` 是同一套流程的命令行版，直接连 matter-server 的 WebSocket（如 `kubectl port-forward` 出来的 `ws://127.0.0.1:5580/ws`），不经过 HA，因此**不更新 HA 的凭证库**。默认演练，`--apply` 才真正操作；创建的 `--apply` 必须配 `--save-dataset 文件`（0600，`O_EXCL` 创建，不覆盖已有文件）。创建支持 `--zigbee-channel`、`--wifi-channel`、`--avoid-channel` 参与自动选信道。
