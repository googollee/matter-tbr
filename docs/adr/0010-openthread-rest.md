---
type: adr
status: 生效
review: ../review.md#adr
---

# 0010 用 OpenThread Border Router REST API 接入 HA

## 决策

Thread 网络由 HA 自带的 OpenThread Border Router 集成和 Thread 面板管理，项目不提供 HA 侧的代码和工具。

固件提供与 `ot-br-posix` 兼容的 REST API，实现用 Espressif [`esp-thread-br`](https://github.com/espressif/esp-thread-br) 中的 `esp_ot_br_server` 组件。组件按固定版本从上游引用，不复制进本仓库，不在本地修改。

设备仍以 Matter over Wi-Fi 方式配对并取得 Wi-Fi 凭证，Matter 的 Thread 边界路由器管理端点保留。设备自己不建网，建网和加入网络由用户在 HA 中发起。

## 依据

- 自定义集成要跟随 HA 和 matter-server 的版本变化持续维护；用 HA 自带的集成，这部分由 HA 维护。
- [F-014](../prd.md#f-014) 到 [F-017](../prd.md#f-017)：HA 自带的集成只通过 `ot-br-posix` 的 REST API 管理边界路由器，上游组件实现了这套接口，见 [Espressif 的 HA 接入说明](https://docs.espressif.com/projects/esp-thread-br/en/latest/codelab/home_assistant.html)。
- [F-002](../prd.md#f-002)：保留 Matter 配对和管理端点。REST API 不负责把设备接入 Wi-Fi。
- REST API 由上游组件提供，边界路由本身不用改。

## 备选方案

### 用自定义集成经 Matter 管理（未采纳）

网络管理走加密且需授权的 Matter 通道，功能也更多，但集成的维护成本由本项目承担。

### 等 HA 自带的 Matter 集成支持经 Matter 管理边界路由器（未采纳）

HA 上游有一组修改，让 Matter 集成支持 Matter Network Infrastructure Manager，并提供导入 Thread 网络、合并网络、轮换密钥和更换信道等操作，总览见 [home-assistant/core#194051](https://github.com/home-assistant/core/pull/194051)。它落地后，网络管理可以走 Matter 通道，不必依赖没有认证的 REST API。

不采纳的原因是这组修改尚未完成，HA 发布版还没有提供这些能力，不能作为接入方式。

这组修改在 HA 发布版中完成后，须重新评估本决策。

### 换用 `esp-thread-br` 的示例固件，去掉 Matter（未采纳）

失去 Matter 配对，要另做一套取得 Wi-Fi 凭证的方式，见 [F-002](../prd.md#f-002)。

### 在 Linux 主机上运行 `ot-br-posix`（未采纳）

需要另一台主机和单独的射频设备，现有开发板用不上。

### 自己实现 REST API（未采纳）

要自己跟随 HA 使用的接口变化，维护成本问题依旧。

### 给 REST API 加认证（未采纳）

HA 的集成只接受一个 URL，无法携带认证信息。

## 影响

- REST API 没有认证：局域网内能访问设备的任何人都能读出 Thread 网络密钥，修改或清除网络。上游组件附带的网页界面同样对局域网开放。组件还允许任意来源的跨域请求，能访问设备的浏览器打开任意网页时，网页脚本也可能做到这些。
- 只能做 HA 自带界面提供的操作：建网时不能指定网络名、信道和密码短语，不能自动选信道，没有设备状态实体，整个旧网络不能迁到另一个网络。
- HA 凭证库只在集成加载等时机读取设备上的凭证，其他工具改动网络后不会立即同步，本项目不把凭证推送给 matter-server。
- 用户要手动填写设备地址，需要让设备的 IP 保持不变。
- Matter 管理端点和 REST API 都能修改网络。
- 上游组件处理清除节点请求后会重启设备，HA 的重置边界路由器操作会清除网络并报错；本项目不修改组件，这个问题要等上游解决。
- 固件增加一个 flash 分区和 HTTP 服务的内存、socket 开销，升级 ESP-IDF 或 Matter SDK 时要同时确认组件版本兼容。
- 保留的 Matter 管理端点默认认为网络只经 Matter 下发，会清掉经 REST API 建的网络，固件要限定它的回滚范围。
- REST 服务使内部 RAM 不足，固件要把部分系统代码改放 flash，代价是这些代码执行变慢。
