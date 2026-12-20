---
type: design
review: review.md#design
---

# 墨水屏插板设计

## 概述

插在开发板 J4 排针上的一块自制小板（`board/`），板上贴 1.54" 墨水屏（200×200，SSD1681，24 脚 0.5 mm FPC），用来显示设备状态，决策见 [0009](adr/0009-eink-display.md)。插板只通过 J4 取电和通信。板子的电气和结构已在实物上验证可行。

屏幕的机械尺寸和引脚见[规格书](reference/waveshare-1.54inch-e-paper-v2-datasheet.pdf)，升压电路参考规格书第 1.6 节和 Waveshare 的[转接板原理图](reference/waveshare-1.54inch-e-paper-module-schematic.pdf)，开发板 J4 的信号见[原理图](reference/esp-thread-br-schematic-v1.3.pdf)，排针位置见[实物图](reference/esp-thread-br-board-front.webp)，开发板 3D 模型的获取方式和原理图版本说明见[参考资料](reference/README.md)。

## 组成与职责

### 装配

- 板子 48.5×40 mm，宽度不超出开发板的 51 mm。2×6 排母（J1）插在开发板 J4 的 1–12 脚上，元件面朝下，板底面离开发板约 11 mm。板子只靠排母悬臂固定，外壳要托住它；四角有 M2 固定孔（φ2.2，不镀铜，孔心距边 2.5 mm）。
- 屏贴在朝上的一面（丝印有屏幕轮廓），屏的 FPC 绕过靠开发板 USB 口一侧的板边折到元件面，插进 FPC 座 J2，板上不开孔。拿到屏后先插好 FPC 再贴，按实际长度前后挪屏；绕板边折 FPC 时折弯处垫软一点，别用锋利的板边折死。
- J2 为 24 脚 0.5 mm、上接触、抽拉式；插线口朝屏 FPC 出线的板边，离板边 4 mm。
- FPC 折到元件面后金手指背对板子，所以 J2 选上接触的座子（座子厂商规格书的订货编码里 E 是 Upper）。
- 上电前先确认屏的 1 脚：显示面朝上看、FPC 朝下时，1 脚在左边。J2 焊盘 n 接屏 FPC 的 25−n 脚。

### 升压电路

电感升压加二极管电荷泵，产生屏需要的正负高压（PREVGH、PREVGL，目标约 ±20 V）：L1 68 µH、Q1 Si1308EDL、D1–D3 MBR0530、R2 3 Ω，元件和值与 Waveshare [转接板原理图](reference/waveshare-1.54inch-e-paper-module-schematic.pdf)一致。`make board-sim` 仿真并按判据检查。

### 零件

料号和装配方式取自嘉立创零件页。

| 位号 | 料号 | 装配方式 |
| --- | --- | --- |
| J2 FPC 座 24P 0.5 mm 上接触、抽拉式 H2.0（AFC07-S24ECA-00）| C262643 | SMT，扩展库 |
| L1 68 µH 450 mA（FNR4012S680MT）| C167796 | SMT，扩展库。焊盘沿用 C167794 的数据，没有逐个核对 |
| Q1 Si1308EDL | C469327 | SMT，扩展库 |
| D1–D3 MBR0530 | C77336 | SMT，扩展库 |
| C2、C5、C7、C9–C13 1 µF 50 V 0603 | C15849 | SMT，基础库 |
| C3、C4 4.7 µF 50 V 1206 | C29823 | SMT，基础库 |
| C6 100 nF 50 V 0603 | C14663 | SMT，基础库 |
| R1 10 kΩ 0603 | C25804 | SMT，基础库 |
| J1 2×6 排母 | C36191 | **手工焊接**，扩展库 |
| R2 3 Ω ±1% 0603 | C23157 | SMT，扩展库。型号里的 "300K" 是 UNI-ROYAL 的编码，不是 300 kΩ |

## 协作方式

固件经 SPI 和几根控制线驱动屏幕，引脚见[关键接口](#关键接口)。

插板的生产文件由脚本生成：

```sh
make board        # 生成 KiCad 工程、跑 DRC、导出嘉立创下单文件
make board-sim    # 重新生成板子,并仿真升压电路、按判据检查
```

`make board` 需要 `kicad-cli`（KiCad 9 以上）和项目的 `.venv`；`make board-sim` 另外需要 ngspice（macOS：`brew install ngspice`）。第一次自动布线要 1–10 分钟，结果缓存在 `out/board/route.cache`。布局改 `board/gen_board.py` 里的 `PARTS`。输出在 `out/board/`（不进仓库）：

| 文件 | 说明 |
| --- | --- |
| `jlc/epaper-gerber.zip` | Gerber + 钻孔，下单用 |
| `jlc/bom.csv`、`jlc/cpl.csv` | 贴片用，格式是嘉立创的 |
| `epaper.kicad_pcb` | KiCad 工程，可以打开检查 |
| `drc.rpt` | DRC 报告 |
| `top.png`、`bottom.png` | 元件面、屏幕面的渲染图 |
| `sim/report.md` | 升压电路仿真报告；网表、日志和 `result.json` 也在 `sim/` |

仿真的假设和判据都在 `board/sim/params.toml`。判据不通过时 `make board-sim` 返回失败。`board/sim/test_sim.py` 是仿真代码的单元测试，`make board-sim` 会先跑它。

## 关键接口

J4 引脚来自 Espressif ESP Thread BR [原理图 v1.3](reference/esp-thread-br-schematic-v1.3.pdf)。

| J4 脚 | GPIO | 用途 | 屏 FPC 脚 |
| --- | --- | --- | --- |
| 1、2 | | GND | 17（VSS）|
| 3 | | 5V，不接 | |
| 4 | | 3V3 | 15、16（VDDIO、VCI）|
| 5 | GPIO15 | MOSI | 14 |
| 6 | GPIO16 | SCK | 13 |
| 7、8 | GPIO3、GPIO46 | 不接 | |
| 9 | GPIO9 | CS | 12 |
| 10 | GPIO14 | DC | 11 |
| 11 | GPIO21 | RST | 10 |
| 12 | GPIO47 | BUSY | 9 |

- 屏的 BS1（8 脚）接地，选 4 线 SPI。
- GPIO21 是开发板上扩展排针 SPI2 的引脚，和 Espressif 的 Sub-Ethernet 子板（同样插 J4）冲突，两块板子不能同时插。

## 相关决策

- [0009 用墨水屏插板显示设备状态](adr/0009-eink-display.md)：屏幕、插板和驱动的选型。
