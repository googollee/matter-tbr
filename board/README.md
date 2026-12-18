# 墨水屏插板

插在开发板 J4 排针上的一块小板,板上贴 1.54" 墨水屏(200×200,SSD1681,24 脚 0.5 mm FPC),用来显示设备状态。决策见 [docs/adr/0009-eink-display.md](../docs/adr/0009-eink-display.md),设计见 [docs/design.md](../docs/design.md)。板子的电气和结构还没有在实物上验证过。

## 怎么装

- 板子 48.5×40 mm。2×6 排母(J1)插在开发板 J4 的 1–12 脚上,元件面朝下,板底面离开发板约 11 mm。板子只靠排母悬臂固定,外壳要托住它;四角有 M2 固定孔(φ2.2,不镀铜,孔心距边 2.5 mm)。
- 屏贴在朝上的一面(丝印有屏幕轮廓),屏的 FPC 绕过板子左边缘折到元件面,插进 FPC 座 J2。拿到屏后先插好 FPC 再贴,按实际长度前后挪屏;绕板边折 FPC 时折弯处垫软一点,别用锋利的板边折死。
- J2 为 24 脚 0.5 mm、上接触、抽拉式;插线口朝屏 FPC 出线的板边,离板边 4 mm。
- FPC 折到元件面后金手指背对板子,所以 J2 选上接触的座子(规格书订货编码里 E 是 Upper)。
- 上电前先确认屏的 1 脚:显示面朝上看、FPC 朝下时,1 脚在左边。J2 焊盘 n 接屏 FPC 的 25−n 脚。

## 升压电路

电感升压加二极管电荷泵,产生屏需要的正负高压(PREVGH、PREVGL,目标约 ±20 V):L1 68 µH、Q1 Si1308EDL、D1–D3 MBR0530、R2 3 Ω,元件和值与 Waveshare 转接板原理图(`docs/reference/waveshare-1.54inch-e-paper-module-schematic.pdf`)一致。`make board-sim` 仿真并按判据检查。

## 信号

J4 引脚来自 Espressif ESP Thread BR 原理图 v1.3。

| J4 脚 | GPIO | 用途 | 屏 FPC 脚 |
| --- | --- | --- | --- |
| 1, 2 | | GND | 17 (VSS) |
| 3 | | 5V,不接 | |
| 4 | | 3V3 | 15, 16 (VDDIO, VCI) |
| 5 | GPIO15 | MOSI | 14 |
| 6 | GPIO16 | SCK | 13 |
| 7, 8 | GPIO3、GPIO46 | 不接 | |
| 9 | GPIO9 | CS | 12 |
| 10 | GPIO14 | DC | 11 |
| 11 | GPIO21 | RST | 10 |
| 12 | GPIO47 | BUSY | 9 |

- 屏的 BS1(8 脚)接地,选 4 线 SPI。
- GPIO21 是开发板上扩展排针 SPI2 的引脚,和 Espressif 的 Sub-Ethernet 子板(同样插 J4)冲突,两块板子不能同时插。

## 生成

```sh
make board        # 生成 KiCad 工程、跑 DRC、导出嘉立创下单文件
make board-sim    # 重新生成板子,并仿真升压电路、按判据检查
```

`make board` 需要 `kicad-cli`(KiCad 9 以上)和项目的 `.venv`;`make board-sim` 另外需要 ngspice(macOS:`brew install ngspice`)。第一次自动布线要 1–10 分钟,结果缓存在 `out/board/route.cache`。布局改 `gen_board.py` 里的 `PARTS`。输出在 `out/board/`(不进仓库):

| 文件 | 说明 |
| --- | --- |
| `jlc/epaper-gerber.zip` | Gerber + 钻孔,下单用 |
| `jlc/bom.csv`、`jlc/cpl.csv` | 贴片用,格式是嘉立创的 |
| `epaper.kicad_pcb` | KiCad 工程,可以打开检查 |
| `drc.rpt` | DRC 报告 |
| `top.png`、`bottom.png` | 元件面、屏幕面的渲染图 |
| `sim/report.md` | 升压电路仿真报告;网表、日志和 `result.json` 也在 `sim/` |

仿真的假设和判据都在 `board/sim/params.toml`。判据不通过时 `make board-sim` 返回失败。`board/sim/test_sim.py` 是仿真代码的单元测试,`make board-sim` 会先跑它。

## 嘉立创的零件

装配方式来自嘉立创零件页(`jlcpcb.com/partdetail/<料号>`)。**库存没有核对,下单时看。**

| 位号 | 料号 | 装配方式 |
| --- | --- | --- |
| J2 FPC 座 24P 0.5 mm 上接触、抽拉式 H2.0(AFC07-S24ECA-00) | C262643 | SMT,扩展库 |
| L1 68 µH 450 mA(FNR4012S680MT) | C167796 | SMT,扩展库。焊盘沿用 C167794 的数据,没有逐个核对,下单预览里看一眼 |
| Q1 Si1308EDL | C469327 | SMT,扩展库 |
| D1–D3 MBR0530 | C77336 | SMT,扩展库 |
| C2、C5、C7、C9–C13 1 µF 50 V 0603 | C15849 | SMT,基础库 |
| C3、C4 4.7 µF 50 V 1206 | C29823 | SMT,基础库 |
| C6 100 nF 50 V 0603 | C14663 | SMT,基础库 |
| R1 10 kΩ 0603 | C25804 | SMT,基础库 |
| J1 2×6 排母 | C36191 | **手工焊接**,扩展库 |
| R2 3 Ω ±1% 0603 | C23157 | SMT,扩展库。型号里的 "300K" 是 UNI-ROYAL 的编码,不是 300 kΩ |

## 下单和到货后要检查

1. **嘉立创 3D 预览里核对方向**:CPL 里的角度是 KiCad 的角度,嘉立创零件库的 0° 方向可能不同。已知 J1 排母在预览里是横着的、Q1 和 J2 是反的,`gen_board.py` 的 `CPL_ROT_OFFSET` 里已经分别补了 90°、180°、180°;J2(C262643)在预览里比封装多转了 180°,已在 `CPL_ROT_OFFSET` 里补了,补完在预览里复核过:黑色抽拉件在靠板边的一侧,焊脚朝板内,固定脚压在两端的大焊盘上。D1–D3、L1 每次下单前再看一眼,二极管方向错了升压不工作。
2. **R2 的阻值**:料号 C23157 型号像 300 kΩ,零件库描述写 3 Ω,预览里看一眼。
3. **手工焊接**:嘉立创的公告写"手工焊接件只能和 SMT 同一面,暂不接顶层贴片、底层插件的订单"。本板是顶层贴片加顶层插件,应该符合。
4. **到货后**:先装一次 FPC,确认插线口方向和 FPC 长度;再上电,刷新时用万用表量 C5 焊盘的 PREVGH(应在 20–23 V)。
5. **机械**:板子下方有 J5 排针(8.62 mm 高),板底面 11 mm,没有干涉,但要实测。

## 来源

- 电感(C167794)的焊盘数据来自嘉立创EDA/EasyEDA 官方库(<https://lceda.cn/>、<https://easyeda.com>),存在 `easyeda_fp.json`。
- FPC 座(C262643)的焊盘按厂商规格书的推荐焊盘图画,规格书从嘉立创零件页(<https://jlcpcb.com/partdetail/C262643>)下载。
- 其余封装来自 KiCad 官方封装库。
- 引脚定义和参考电路来自 Waveshare 1.54" 墨水屏 V2 规格书和转接板原理图,见 [参考资料](../docs/reference/README.md)。
