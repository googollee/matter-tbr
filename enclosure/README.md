# 外壳


用 OpenSCAD 设计，分两件打印，合并后用 4 颗 M3 沉头螺丝固定：

- **底壳**：开发板嵌在里面，底面凹刻 Matter 配对 QR 和手动配对码。
- **上盖**：外接的 WS2812 模块嵌在盖子里，LED 完全镂空，模块用 2 颗 M2 × 6 自攻螺丝（带 M2 垫圈）固定在盖子的立柱上；顶面完全平整，没有凸起，也不需要支撑。两个按键各是一根长导杆，直接顶到 S3 的 BOOT / RESET 键（盖子上刻 B / R）。

整机外形约 56.6 × 68.4 × 24 mm（底壳 6.6 mm，上盖 17.4 mm）。两个 USB-C 口在右侧开口，S3 天线和 H2 天线伸出的两端被外壳包住。

```
enclosure/
├── enclosure.scad       外壳，单文件，不引用别的 scad
├── stl/                 导出的打印文件
└── images/
```

用法：

```bash
make enclosure    # 生成 out/enclosure/base.stl（底壳，底面朝下）和 lid.stl（上盖，已翻面：外表面朝下，导杆已在孔里，无需支撑）
```

它先由 `scripts/gen_enclosure_data.py` 读取 `config/device.yaml` 和 `device.local.yaml`，把 passcode、discriminator、VID、PID 用 `-D` 参数传给 OpenSCAD 渲染，本机的配对码不会写进仓库里的文件。渲染后会把外壳自己算出的 QR 和手动配对码，与 `make config` 生成的 `out/onboarding_codes.csv` 比对；改过 `config/` 后要先 `make config`，否则会报不一致。

CI（`.github/workflows/enclosure.yml`）在外壳相关文件变化时用两个版本的 OpenSCAD 各跑一次 `make enclosure`：Ubuntu 源里的版本（24.04 是 2021.01，最老的要求）和官方最新的 snapshot。snapshot 失败只提醒，不挡 CI。

手动预览或调试时，直接用 OpenSCAD 打开 `enclosure/enclosure.scad`（用文件开头的默认测试值），改 `part`，或命令行传参：`openscad -o x.stl -D 'part="assembly"' enclosure/enclosure.scad`。`part` 可取 `base`、`lid`、`assembly`（整机，含开发板和 LED 模块的示意体）、`exploded`（爆炸图）、`check_base` / `check_lid` / `check_fit`（干涉检查，结果应为空）。

要点：

- **螺丝**：M3 × 10 沉头，从底壳底面穿入，拧进上盖立柱的 2.6 mm 孔（自攻）。立柱都在天线伸出的空角里，不占 PCB。
- **板子**：没有安装孔，靠底壳四周的墙和 PCB 下的支撑垫定位，PCB 底面离底板 2 mm，给 J4/J5 的针脚尾部留位。
- **按键**：导杆和上盖一起打印在孔里，靠圆环下面 3 根 0.9 mm 的断点柱固定。**装机前先把每个键的圆帽用力按到底**，断点柱会断开，之后导杆就能在孔里自由滑动：圆帽向下被台肩挡住（行程 0.8 mm），向上被圆环挡住，不会掉出来。杆尖离按键 0.35 mm，杆穿过一根长约 7 mm 的导向管，防止歪斜。按不断就把 `fuse_d` 改小，太容易断就改大。
- **估计值**：PCB 厚度（1.6）、2×3 排母的高度和尾针长度、LED 模块的外形和 LED 位置都没有来源数据，实测后改文件开头的参数。
- **二维码**：QR 编码在 `enclosure.scad` 里自己实现，与 SDK 的结果一致（默认值和一个非默认值都核对过）。底面的 QR 板按颜色分层（M600 换色），层高、位置等细节见文件里 `matter_label_plate` 的注释。
- 板子的尺寸和坐标来自官方 STEP 模型，见 [board/README.md](../board/README.md)。
