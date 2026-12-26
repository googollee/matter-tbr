#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
"""用开发板的包络模型核对外壳：干涉检查、压柱是否落在 PCB 上，以及插板能否沿预设路径装进前壳的角托。

用法：python3 check_fit.py

开发板的包络（元件的包围盒）在 enclosure.scad 里，由官方的 STEP 模型量得，所以不需要外部文件。
只用标准库和 openscad 命令。有任何一项不通过就以非零状态退出。
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPENSCAD = os.environ.get("OPENSCAD", "openscad")
TOL = 0.01          # 干涉体积的容差，mm3
MARGIN = 0.1        # 插板和屏幕每边外扩的量，模拟打印和粘贴的误差
CONTACT_DZ = 0.1    # 接触检查：压柱下移、凸台上移的量

# 插板装入前壳的路径：先靠左（让开两个角托），从开口方向竖直送到滑行高度，再向右平移到位，最后落下压在角托上。
# 路径上每个姿态下插板外扩 MARGIN；最后一步是插板贴着角托的终态，不外扩。
SLIDE_LEFT = -6.0                                           # 靠左的平移量：板右缘外扩后要在角托尖（右缘左侧 5.7 mm）之外
SLIDE_DZ = 0.15                                             # 平移时抬高的量：外扩后的板底要高过角托托板（至少 MARGIN），外扩后的屏幕顶面又不能撞面板（至多 SCREEN_GAP - MARGIN）
RISE = [SLIDE_LEFT, [-15.0 + i for i in range(15)] + [SLIDE_DZ]]        # 竖直送入：z 方向从 -15 升到滑行高度
SLIDE = [-6.0 + 0.5 * i for i in range(13)]                 # 平移到位：-6.0 … 0.0
DROP = [0.15, 0.1]                                          # 落下，再贴到角托上；外扩后的板底不能低于托板，所以最后一步才回到终态


def stl_volume(path):
    """ASCII STL 的体积。OpenSCAD 的 STL 默认是 ASCII。"""
    pts = [tuple(map(float, m)) for m in re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", Path(path).read_text())]
    vol = 0.0
    for i in range(0, len(pts), 3):
        a, b, c = pts[i:i + 3]
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
    return abs(vol)


def overlap(body, tmp):
    """用 OpenSCAD 算 body 的体积。交集为空时 OpenSCAD 报错且不写文件，体积为 0。"""
    scad, stl = Path(tmp) / "q.scad", Path(tmp) / "q.stl"
    scad.write_text(f'use <{HERE / "enclosure.scad"}>\n{body}\n')
    stl.unlink(missing_ok=True)
    r = subprocess.run([OPENSCAD, "-o", str(stl), str(scad)], capture_output=True, text=True)
    if not stl.exists():
        if "empty" in r.stderr:
            return 0.0
        raise RuntimeError(f"openscad 失败：\n{r.stderr}")
    return stl_volume(stl)


def check_controls(tmp):
    """对照：这些已知会相交的组合必须报出体积，否则说明检查本身没起作用（比如模型被 OpenSCAD 当成空几何）。"""
    controls = {
        "开发板包络与 PCB 范围": "intersection() { dev_board(); translate([0, 0, -1.3]) cube([51, 51, 1.6]); }",
        "左移 2.1 mm 且下沉 0.3 mm 的插板与前壳": "intersection() { front_shell(); plugin_pose(0, -2.1, -0.3, 0); }",
        "下移 1 mm 的小柱与开发板按键": "intersection() { translate([0, 0, -1]) button_boot(); dev_board(); }",
        "上移 4 mm 的后壳与开发板": "intersection() { translate([0, 0, 4]) back_shell(); dev_board(); }",
    }
    bad = []
    for name, body in controls.items():
        v = overlap(body, tmp)
        print(f"  {name}: {v:.1f} mm3")
        if v <= TOL:
            bad.append(f"对照「{name}」没有相交，检查本身无效")
    return bad


def check_interference(tmp):
    """外壳各件与开发板、插板、屏幕和 J1 排母的干涉。"""
    shells = {"前壳": "front_shell();", "后壳": "back_shell();",
              "BOOT 小柱": "button_boot();", "RST 小柱": "button_rst();"}
    others = {"开发板": "dev_board();", "插板和屏幕": "plugin_board();", "J1": "j1_socket();"}
    bad = []
    for sn, s in shells.items():
        for on, o in others.items():
            v = overlap(f"intersection() {{ {s} {o} }}", tmp)
            print(f"  {sn} × {on}: {v:.3f} mm3")
            if v > TOL:
                bad.append(f"{sn}与{on}干涉 {v:.2f} mm3")
    return bad


def check_hold(tmp):
    """压柱和后壳凸台与 PCB 的接触：名义尺寸下贴着板面，不穿进去（干涉检查已确认体积为 0）；
    把压柱下移、凸台上移 CONTACT_DZ 后，必须穿进 PCB，才说明它们真的落在 PCB 上，不是悬在旁边。"""
    bad = []
    for name, body in {
        "J 压柱": f"translate([0, 0, -{CONTACT_DZ}]) hold_post_j();",
        "F 压柱": f"translate([0, 0, -{CONTACT_DZ}]) hold_post_f();",
        "H 压柱": f"translate([0, 0, -{CONTACT_DZ}]) hold_post_h();",
        "压柱下的后壳凸台": f"translate([0, 0, {CONTACT_DZ}]) clamp_pads();",
    }.items():
        v = overlap(f"intersection() {{ {body} dev_pcb(); }}", tmp)
        print(f"  {name}（偏移 {CONTACT_DZ} mm）× PCB: {v:.3f} mm3")
        if v <= TOL:
            bad.append(f"{name}没有落在 PCB 上")
    return bad


def check_insertion(tmp):
    """插板外扩 MARGIN 后，沿预设路径装入前壳；最后是不外扩的终态，贴着角托。"""
    poses = [(0, RISE[0], dz, MARGIN) for dz in RISE[1]]
    poses += [(0, tx, SLIDE_DZ, MARGIN) for tx in SLIDE]
    poses += [(0, 0.0, dz, MARGIN) for dz in DROP]
    poses += [(0, 0.0, 0.0, 0.0)]
    bad = []
    for phi, tx, dz, m in poses:
        v = overlap(f"intersection() {{ front_shell(); plugin_pose({phi}, {tx}, {dz}, {m}); }}", tmp)
        if v > TOL:
            bad.append(f"插板姿态（平移 {tx}，z 偏移 {dz}，外扩 {m}）与前壳干涉 {v:.2f} mm3")
    print(f"  检查了 {len(poses)} 个姿态，{len(bad)} 个干涉")
    return bad


def main():
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        print("对照（应大于 0，证明检查有效）：")
        problems += check_controls(tmp)
        print("干涉检查（应为 0）：")
        problems += check_interference(tmp)
        print("压柱和凸台落在 PCB 上（应大于 0）：")
        problems += check_hold(tmp)
        print(f"装入检查（插板每边外扩 {MARGIN} mm）：")
        problems += check_insertion(tmp)
    if problems:
        print("不通过：")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print("通过")


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit(__doc__)
    main()
