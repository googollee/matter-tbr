# 固件资源占用

“任务栈”一节是经 Matter 管理 Thread 网络时实测的,当时固件里还没有 REST 服务,之后没有重测;REST 服务新增的 `httpd` 和 `thread_rest` 两个任务(各配置 8192)也没有测过峰值。“堆与存储”一节是加入 REST 服务后实测的。

## 任务栈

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

## 堆与存储

| 项 | 数值 |
| --- | --- |
| 内部 RAM 静态占用 | 约 142 KB（D/IRAM） |
| 内部 RAM 空闲，未配对（BLE 在广播） | 启动后 45 秒内最低约 55 KB（ESP-IDF v5.5.5 上测得，升级后未重测） |
| 内部 RAM 空闲，已配对且 Thread 为 Leader | 启动后 55 秒内最低约 103 KB |
| PSRAM | 总计约 2.08 MB；空闲约 1.84~1.87 MB |
| Flash | 8 MB；`ota_0` / `ota_1` 各 2500 KB（当前 app 镜像约 1.92 MB）、`fctry` 24 KB（偏移 0x511000）、`rcp_fw` 640 KB（H2 的 RCP 镜像）、`web_storage` 200 KB（REST 服务的网页文件）、`nvs` 48 KB |

内部 RAM 数字取自开机日志的 `Current free heap`,没有覆盖 HA 长时间访问、有 Thread 子设备入网和 OTA。

**移到 flash 的代码。** 加入 REST 服务后,未配对时开机空闲内部 RAM 只剩约 14 KB。`sdkconfig.defaults` 把 Wi-Fi、FreeRTOS、heap、ringbuf 的代码改放 flash,静态占用从约 205 KB 降到约 164 KB（ESP-IDF v5.5.5 上的数字；升到 v5.5.7 后进一步降到上表的值，原因没有分析）。对 Wi-Fi 吞吐量的影响没有测过。
