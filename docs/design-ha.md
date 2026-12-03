---
type: design
review: review.md#design
---

# HA 集成设计

## 概述

HA 集成 `thread_br` 为每个 Thread 边界路由器提供状态实体、操作和凭证维护。它复用 HA 的 Matter 集成已有的 matter-server 连接发现边界路由器节点，每个节点一个状态协调器，定期直接读设备；创建网络、迁移信道、采纳网络和同步凭证由管理器编排，同一时刻每个设备只做一个操作。

创建、迁移、选信道、凭证状态判断等核心逻辑是纯逻辑模块，不依赖 HA，只依赖一个发送 Matter 命令的接口，因此命令行工具和测试可以复用。

## 组成与职责

```
HA 的 Matter 集成 ──(复用其 matter 客户端)──┐
                                            ▼
              ThreadBrManager（每个已加载的 Matter 条目一个）
               ├─ 节点发现：订阅 Matter 节点的增删改事件
               ├─ 每个边界路由器一个 Coordinator ── 定期读设备状态
               ├─ 操作：创建、采纳、迁移信道、同步（互斥）
               ├─ 凭证对账：自动同步与修复提示
               └─ 实体：传感器、二进制传感器、按钮
```

| 模块 | 职责 | 依赖 HA |
| --- | --- | --- |
| `dataset.py` | 生成 dataset、构造迁移用的 Pending Dataset、TLV 编解码 | 否 |
| `channels.py` | 自动选信道 | 否 |
| `create.py` | 创建网络流程；一次读出设备完整状态 | 否 |
| `change.py` | 迁移信道和整网迁移流程 | 否 |
| `credentials.py` | 判断 HA 凭证库相对设备的状态 | 否 |
| `coordinator.py`、`entity.py` | 定期读状态、实体基类 | 是 |
| `manager.py` | 节点发现、操作编排、自动同步、修复提示 | 是 |
| `sensor.py`、`binary_sensor.py`、`button.py` | 实体平台 | 是 |
| `services.py`、`repairs.py`、`config_flow.py` | 操作、修复流程、选项流程 | 是 |
| `const.py` | 常量 | 否 |

纯逻辑模块只依赖接口 `send_command(command, **args)`：在 HA 里由 Matter 集成的客户端实现，在命令行工具里由 WebSocket 适配器实现，在测试里由模拟设备实现，划分的决策见 [0006](adr/0006-ha-integration.md)。

集成只允许一个实例，依赖 `matter`、`repairs`、`thread` 三个 HA 集成；集成方式的决策见 [0006](adr/0006-ha-integration.md)。其他文档：开发、测试方法和固件资源占用见 `homeassistant/README.md`。

## 协作方式

**发现节点。** 管理器订阅 Matter 客户端的节点增删改事件，把带有 Thread 边界路由管理 cluster 的端点当作边界路由器，为它创建协调器和设备。Matter 条目状态变化时，本集成随之重载。

**状态读取。** 协调器定期直接读设备，收到相关属性变化通知时也触发读取（见 [0007](adr/0007-state-polling.md)）。每次刷新同时更新凭证状态和 HA 首选网络的信息。读不到设备时实体不可用。

**操作。** 创建、采纳、迁移信道、同步由管理器编排，共用一个互斥标记，进行中其他操作和自动同步都暂停。操作结束时先刷新一次状态，再解除互斥、发出通知、重新评估凭证状态。

**结果判定。** 设备明确拒绝立即失败；结果不明时不重发，改为轮询设备状态判断是否生效，见 [0005](adr/0005-thread.md)。

**创建网络。** 预检查设备没有网络 → 选信道、生成 dataset → 下发并提交 → 保存凭证。保存失败的处理见 [0008](adr/0008-credential-sync.md)。

**采纳网络。** dataset 来自指定的另一个边界路由器，否则来自 HA 的首选网络。设备没有网络时，走与创建相同的下发流程；设备已在另一个网络时，走整网迁移。

**迁移信道和整网迁移。** 预检查设备有网络、是 Leader、没有待生效的 Pending Dataset → 读当前 Active Dataset → 构造 Pending Dataset（Active Timestamp 须大于当前，否则网格会忽略）→ 提交 → 轮询设备直到信道或 Extended PAN ID 变为目标，最长等延迟加两分钟 → 读回设备上的 dataset 保存。超时仍未切换时报告「稍后再看」，之后由自动同步接手。

**凭证对账。** 每次刷新后，由管理器根据凭证状态决定自动同步或创建修复提示，规则见 [0008](adr/0008-credential-sync.md)。修复提示只在内存里，每次启动重新评估。

**自动选信道。** 输入为 ZHA 当前信道、选项里的 Wi-Fi 信道和要避开的 Thread 信道，输出一个信道，并带上被排除的信道及原因，用于日志；规则见 [0005](adr/0005-thread.md)。

## 关键接口

### 操作

目标均为 `thread_br` 的设备。

| 操作 | 字段 | 说明 |
| --- | --- | --- |
| `thread_br.create_network` | `network_name`、`channel`、`passphrase`（均可选） | 创建网络；不填则网络名随机、信道自动选 |
| `thread_br.adopt_network` | `source_device`、`delay`（均可选） | 让设备加入已有网络；`delay` 30 到 600 秒，默认 120 |
| `thread_br.change_channel` | `channel`、`delay`（均可选） | 迁移信道；不填信道则自动选 |
| `thread_br.sync_network` | 无 | 从设备读回凭证，保存到 HA 凭证库并同步给 matter-server |

### 选项

| 选项 | 取值 | 说明 |
| --- | --- | --- |
| `wifi_channels` | 1 到 14，多选 | 附近的 2.4 GHz Wi-Fi 信道 |
| `avoid_channels` | 11 到 26，多选 | 要避开的 Thread 信道 |

### 实体

每个边界路由器一个设备，通过「连接到」关联 Matter 设备。

| 实体 | 类型 | 内容 |
| --- | --- | --- |
| 网络 | 传感器 | `none`、`creating`、`changing`、`active`；`active` 时属性为网络名、信道、PAN ID、Extended PAN ID，不含密钥 |
| 信道、角色 | 传感器 | 当前信道；Thread 角色 |
| 凭证 | 传感器 | `no_network`、`saved`、`missing`、`out_of_sync` |
| 邻居数、路由器数 | 传感器 | 邻居表和路由表条目数 |
| 分区 ID、Leader 路由器 ID | 传感器 | 默认禁用 |
| 首选网络 | 传感器 | `no_preferred`、`adopted`、`different`；`different` 且设备在另一个网络时，属性带邻居数 |
| 接口 | 二进制传感器 | Thread 接口是否在运行 |
| 网络故障 | 二进制传感器 | 有故障时为开，属性列出故障 |
| 创建网络 | 按钮 | 设备没有网络且不繁忙时可用 |
| 采纳首选网络 | 按钮 | 仅在首选网络与设备所在网络不同且不繁忙时可用 |

「网络」传感器的状态由管理器在设备状态上叠加：设备没有网络为 `none`；正在创建为 `creating`；本集成正在迁移，或设备上有尚未生效的 Pending Dataset 为 `changing`；其余为 `active`。

### 修复提示

| 提示 | 触发 | 处理 |
| --- | --- | --- |
| 凭证没有保存 | 凭证状态为 `missing` | 用户确认后同步 |
| 凭证已过期 | 凭证状态为 `out_of_sync` | 用户确认后同步 |

### 纯逻辑模块依赖的接口

`send_command(command, **args)`：向某个节点发送一条 Matter 命令并返回结果，不带客户端侧超时，调用方自己限制等待时间。

## 数据

### 设备状态

一次读取得到的边界路由器完整状态：

| 字段 | 含义 |
| --- | --- |
| `interface_enabled` | Thread 接口是否运行 |
| `active_timestamp`、`pending_timestamp` | Active、Pending Dataset 的时间戳；有 Active 即有网络，有 Pending 即有待生效的迁移 |
| `channel`、`role` | 当前信道、路由角色 |
| `network_name`、`pan_id`、`extended_pan_id` | 网络标识 |
| `neighbor_count`、`route_count` | 邻居表、路由表条目数 |
| `partition_id`、`leader_router_id` | 分区和 Leader 信息 |
| `faults` | 网络故障列表 |

### 凭证库条目

HA 的 Thread 凭证库中的每个网络，用 Extended PAN ID 和 Active Timestamp 参与凭证状态判断：

| 条件 | 凭证状态 |
| --- | --- |
| 设备没有网络 | `no_network` |
| 凭证库没有同 Extended PAN ID 的条目 | `missing` |
| 凭证库的 Active Timestamp 比设备旧 | `out_of_sync` |
| 其他情况（包括读不到设备的 Extended PAN ID） | `saved` |

### 对外有意义的取值

| 项 | 值 |
| --- | --- |
| 状态轮询周期 | 30 秒 |
| 迁移延迟的范围和默认值 | 30 到 600 秒，默认 120 秒 |

其余超时和重试参数见代码中的常量。

## 相关决策

- [0005 Thread 网络管理方案](adr/0005-thread.md)：创建、迁移、采纳、选信道，以及不做的事。
- [0006 HA 集成方式](adr/0006-ha-integration.md)：独立集成、复用 Matter 连接、独立设备、核心逻辑与 HA 分离。
- [0007 状态读取方式](adr/0007-state-polling.md)：直读设备、轮询加事件触发。
- [0008 Thread 凭证同步策略](adr/0008-credential-sync.md)：凭证存放、自动同步、启动时的提示。
