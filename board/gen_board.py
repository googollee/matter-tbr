#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
"""生成墨水屏插板的 KiCad PCB(含简易自动布线)、嘉立创 BOM 和 CPL。

用法: python3 gen_board.py <输出目录>

坐标约定(F 面视角):
  板子所有元件和排母都在 F.Cu(这样嘉立创的 SMT 与手工焊接在同一面),
  F.Cu 一面朝下对着开发板,屏幕贴在朝上的 B.Cu 一面。
  所以本文件里的坐标是"从下往上看"的镜像坐标:
      kx = BOARD_W - X_dev,  ky = BOARD_Y1 - Y_dev
  X_dev / Y_dev 是 docs/reference/README.md 里的开发板坐标
  (原点在开发板左下角,H2 在上,USB 在右,从上往下看)。

封装来源:
  - 0603 阻容、SOT-323、SOD-123、2x6 排母:KiCad 官方封装库
  - 电感 C167794:嘉立创EDA/EasyEDA 官方库(https://lceda.cn/、https://easyeda.com)
    的焊盘数据,由 easyeda_fp.json 转换而来
  - FPC 座 C262643:按厂商规格书(钜硕 JUSHUO AFC07-S24ECA-00)的推荐焊盘图画
"""
import csv
import heapq
import json
import math
import sys
import uuid
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
import os
KICAD_FP = Path(os.environ.get("KICAD_FOOTPRINTS", "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"))

# ---------------------------------------------------------------- 板型
BOARD_W = 49.0          # 板子右边缘,也是和开发板坐标换算的基准(X_dev 0 对应这里)
BOARD_X0 = 0.5          # 板子左边缘(FPC 绕边的一侧),实际板宽 BOARD_W - BOARD_X0 = 48.5
BOARD_H = 40.0          # Y_dev 7..47
BOARD_Y1 = 47.0
CORNER_R = 1.5
HOLE_D = 2.2            # 固定孔(M2 螺钉的通孔,不镀铜)
HOLES = [(BOARD_X0 + 2.5, 2.5), (BOARD_W - 2.5, 2.5), (BOARD_X0 + 2.5, BOARD_H - 2.5), (BOARD_W - 2.5, BOARD_H - 2.5)]   # 四角,F 面坐标
HOLE_CL = 0.25          # 孔壁到铜的最小间距
OX, OY = 20.0, 150.0    # 板子在 KiCad 页面里的偏移(只影响文件里的绝对坐标)

LSHIFT = 2.1    # 除 J1 外的元件和出线整体离开左板边挪的距离:J2 座子深,插线口要离板边 4 mm(FPC 补强板要在板边内平放)
TITLE_X = 30.0 + LSHIFT   # 标题丝印的中心 x,跟着元件一起挪,免得压到 R1 的焊盘
STUB_X = 9.55 + LSHIFT   # FPC 出线伸到的 x
FPC_SHIFT = 4.4 - LSHIFT   # J2 向板边挪的距离。插线口朝左板边,距板边 4 mm;屏的 FPC 绕板边到 F 面插入
SCREEN_X0 = 3.0   # 屏幕左边(出 FPC 的短边)的 x 坐标,离板左边缘 SCREEN_X0 - BOARD_X0;和插线口位置一起决定 FPC 长度够不够

# 工艺
W = 0.25        # 线宽
CL = 0.15       # 间距
VIA_D, VIA_DR = 0.6, 0.3
VIA_PAD_GAP = 0.15   # 过孔环到焊盘的最小距离
EDGE_CL = 0.3
GRID = 0.1
G0 = 0.05       # 格点中心 = G0 + GRID * i


def uid():
    return str(uuid.uuid4())


# ---------------------------------------------------------------- s-expr
def sexp_parse(text):
    tokens = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c in "()":
            tokens.append(c)
            i += 1
        elif c == '"':
            j = i + 1
            while text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            tokens.append(("s", text[i + 1:j]))
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in ' \t\r\n()"':
                j += 1
            tokens.append(text[i:j])
            i = j
    pos = 0

    def rd():
        nonlocal pos
        if tokens[pos] == "(":
            pos += 1
            out = []
            while tokens[pos] != ")":
                out.append(rd())
            pos += 1
            return out
        t = tokens[pos]
        pos += 1
        return t[1] if isinstance(t, tuple) else t

    return rd()


def sub(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def lib_pads(path):
    """从 KiCad .kicad_mod 取焊盘: [(name,type,shape,x,y,w,h,drill,layers,rratio)]"""
    tree = sexp_parse(Path(path).read_text())
    pads = []
    for p in sub(tree, "pad"):
        at = sub(p, "at")[0]
        size = sub(p, "size")[0]
        dr = sub(p, "drill")
        rr = sub(p, "roundrect_rratio")
        pads.append(dict(
            name=p[1], type=p[2], shape=p[3],
            x=float(at[1]), y=float(at[2]),
            w=float(size[1]), h=float(size[2]),
            drill=float(dr[0][1]) if dr and dr[0][1] != "oval" else (float(dr[0][2]) if dr else 0),
            rratio=float(rr[0][1]) if rr else 0.25,
        ))
    return pads


def smd_pad(name, x, y, w, h, shape="roundrect", rr=0.25):
    return dict(name=name, type="smd", shape=shape, x=x, y=y, w=w, h=h, drill=0, rratio=rr)


def easyeda_fp():
    """电感(C167794)的焊盘,单位 mm,原点取 EasyEDA 封装原点。"""
    d = json.loads((HERE / "easyeda_fp.json").read_text())
    out = {}
    for lcsc, data in d.items():
        if lcsc.startswith("_"):
            continue
        ox, oy = data["origin"]
        pads = []
        for s in data["pads"]:
            f = s.split("~")
            cx, cy, w, h = float(f[2]), float(f[3]), float(f[4]), float(f[5])
            pads.append(smd_pad(f[8], (cx - ox) * 0.254, (cy - oy) * 0.254,
                                w * 0.254, h * 0.254, shape="rect"))
        out[lcsc] = pads
    return out


FP_LIB = {
    "C262643": lambda: fpc_pads(),
    "R_0603": lambda: lib_pads(KICAD_FP / "Resistor_SMD.pretty/R_0603_1608Metric.kicad_mod"),
    "C_0603": lambda: lib_pads(KICAD_FP / "Capacitor_SMD.pretty/C_0603_1608Metric.kicad_mod"),
    "C_1206": lambda: lib_pads(KICAD_FP / "Capacitor_SMD.pretty/C_1206_3216Metric.kicad_mod"),
    "SOT-323": lambda: lib_pads(KICAD_FP / "Package_TO_SOT_SMD.pretty/SOT-323_SC-70.kicad_mod"),
    "SOD-123": lambda: lib_pads(KICAD_FP / "Diode_SMD.pretty/D_SOD-123.kicad_mod"),
    "HDR-2x6": lambda: lib_pads(KICAD_FP / "Connector_PinSocket_2.54mm.pretty/PinSocket_2x06_P2.54mm_Vertical.kicad_mod"),
}
_ee = None


def fpc_pads():
    """C262643(JUSHUO AFC07-S24ECA-00,上接触、抽拉式,高 2.0)。0° 时信号焊盘在 +y、插线口朝 -y,
    1 脚在 +x(规格书俯视图转 180°)。尺寸取规格书推荐焊盘图:信号 0.30x1.20、间距 0.5(1 脚到 24 脚中心距 11.50);
    固定焊盘 2.20x3.30,中心距 14.70(信号焊盘两端各外推 0.50 到固定焊盘内沿);
    信号焊盘外端到固定焊盘外沿 4.42,固定焊盘内沿比信号焊盘外端缩进 1.12。
    原点取在插线口一侧固定焊盘外沿的中线上再往里 2.90(和旧座子的外沿位置对齐,插线口离板边的距离不变):
    固定焊盘外沿 y=-2.90、内沿 y=+0.40、中心 y=-1.25;信号焊盘外端 y=+1.52、中心 y=+0.92。
    25、26 是固定焊盘。"""
    pads = [smd_pad(str(n), 5.75 - 0.5 * (n - 1), 0.92, 0.30, 1.20, shape="rect") for n in range(1, 25)]
    pads += [smd_pad("25", -7.35, -1.25, 2.20, 3.30, shape="rect"),
             smd_pad("26", 7.35, -1.25, 2.20, 3.30, shape="rect")]
    return pads


def get_pads(fp):
    global _ee
    if fp in FP_LIB:
        return FP_LIB[fp]()
    if _ee is None:
        _ee = easyeda_fp()
    return _ee[fp]


# ---------------------------------------------------------------- 器件与网络
# FPC 24 脚定义见 Waveshare 规格书第 1.5 节、参考电路见第 1.6 节(docs/reference/)
FPC_NETS = {
    2: "GDR", 3: "RESE", 5: "VSH2", 8: "GND", 9: "BUSY", 10: "RST", 11: "DC", 12: "CS",
    13: "SCK", 14: "MOSI", 15: "3V3", 16: "3V3", 17: "GND", 18: "VDD", 19: "VPP", 20: "VSH1",
    21: "PREVGH", 22: "VSL", 23: "PREVGL", 24: "VCOM",
}
# J4 排针(Espressif ESP Thread BR 原理图 v1.3):1,2=GND 3=5V 4=3V3 5=GPIO15 6=GPIO16
# 7=GPIO3 8=GPIO46 9=GPIO9 10=GPIO14
# 信号按 FPC 上六条线的上下顺序(MOSI、SCK、CS、DC、RST、BUSY)依次接到 5/6、9/10、11/12 脚,
# 每对线接一排排母,外列(奇数脚)从上方接入,线与线之间不用交叉;7、8 脚(GPIO3、GPIO46,
# 都是 strapping 脚)不接。
J4_NETS = {1: "GND", 2: "GND", 4: "3V3", 5: "MOSI", 6: "SCK", 9: "CS", 10: "DC", 11: "RST", 12: "BUSY"}

# ref: (footprint, value, lcsc, kx, ky, rot, {pad: net})
PARTS = {
    "J1": ("HDR-2x6", "2x6 female", "C36191", 0, 0, 0, None),   # 焊盘按位置单独算
    "J2": ("C262643", "FPC 24P 0.5mm", "C262643", 10.6 - FPC_SHIFT, 20.0, 90, None),
    # 布局参照 Waveshare 官方 1.54" 模块:接 FPC 脚的电容排成一列紧挨 FPC 座,顺序和脚号一致、等间距,
    # 升压电路放在电容列上方旁边,三个二极管排成一列。J4 信号(9-14 脚)沿中间走廊直接去 J1。
    # GDR、RESE 两个脚的对手元件在走廊上面,出线从座子下面往左穿出,在固定焊盘和信号焊脚之间嵌套地绕上去,不穿过信号走廊。
    # 电容列(FPC 24 到 18 脚,从上到下):VCOM、PREVGL、VSL、PREVGH、VSH1、VPP、VDD
    "C12": ("C_0603", "1uF 50V", "C15849", 14.0, 10.35, 0, {"1": "VCOM", "2": "GND"}),
    "C10": ("C_0603", "1uF 50V", "C15849", 14.0, 12.65, 0, {"1": "VSL", "2": "GND"}),
    "C9": ("C_0603", "1uF 50V", "C15849", 14.0, 14.95, 0, {"1": "VSH1", "2": "GND"}),
    "C13": ("C_0603", "1uF 50V", "C15849", 14.0, 16.1, 0, {"1": "VPP", "2": "GND"}),
    "C7": ("C_0603", "1uF 50V", "C15849", 14.0, 17.25, 0, {"1": "VDD", "2": "GND"}),
    # 3V3 去耦(FPC 15、16 脚)
    "C6": ("C_0603", "100nF 50V", "C14663", 16.8, 17.7, 0, {"1": "3V3", "2": "GND"}),
    "C4": ("C_1206", "4.7uF 50V", "C29823", 22.4, 17.7, 0, {"1": "3V3", "2": "GND"}),
    # FPC 5 脚:VSH2
    "C2": ("C_0603", "1uF 50V", "C15849", 14.0, 23.75, 0, {"1": "VSH2", "2": "GND"}),
    # 升压电路(走廊上面)
    "R1": ("R_0603", "10K", "C25804", 18.4, 2.0, 0, {"1": "GDR", "2": "GND"}),
    "Q1": ("SOT-323", "SI1308EDL", "C469327", 18.4, 4.6, 0, {"1": "GDR", "2": "RESE", "3": "N"}),
    "R2": ("R_0603", "3R", "C23157", 18.4, 7.2, 0, {"1": "RESE", "2": "GND"}),
    "C3": ("C_1206", "4.7uF 50V", "C29823", 23.0, 4.4, 0, {"1": "N", "2": "X"}),
    "D2": ("SOD-123", "MBR0530", "C77336", 23.0, 9.4, 0, {"1": "GND", "2": "X"}),   # 阳极(2 脚)接 X、阴极接地,和 Waveshare 参考电路一致
    "D3": ("SOD-123", "MBR0530", "C77336", 23.0, 11.8, 0, {"1": "PREVGH", "2": "N"}),
    "C5": ("C_0603", "1uF 50V", "C15849", 14.0, 13.8, 0, {"1": "PREVGH", "2": "GND"}),
    "D1": ("SOD-123", "MBR0530", "C77336", 23.0, 7.0, 180, {"1": "X", "2": "PREVGL"}),
    "C11": ("C_0603", "1uF 50V", "C15849", 14.0, 11.5, 0, {"1": "PREVGL", "2": "GND"}),
    "L1": ("C167794", "68uH 450mA", "C167796", 31.0, 7.0, 180, {"1": "3V3", "2": "N"}),
}
# 除 J1(按开发板坐标定位)和 J2(已含 FPC_SHIFT)外,元件整体右移 LSHIFT
PARTS = {ref: (v if ref in ("J1", "J2") else (*v[:3], v[3] + LSHIFT, *v[4:])) for ref, v in PARTS.items()}


def j4_pos(p):
    k = (p - 1) // 2
    x_dev = 2.77 if p % 2 == 1 else 5.31
    y_dev = 33.07 - 2.54 * k
    return BOARD_W - x_dev, BOARD_Y1 - y_dev


def rot_pt(x, y, deg):
    """KiCad 旋转:(x,y) 逆时针(视觉上)转 deg 度,y 轴向下。"""
    t = math.radians(deg)
    return x * math.cos(t) + y * math.sin(t), -x * math.sin(t) + y * math.cos(t)


class Pad:
    def __init__(self, ref, d, kx, ky, rot, net):
        self.ref, self.d, self.net = ref, d, net
        lx, ly = rot_pt(d["x"], d["y"], rot)
        self.cx, self.cy = kx + lx, ky + ly
        w, h = d["w"], d["h"]
        if int(round(rot)) % 180 == 90:
            w, h = h, w
        self.hw, self.hh = w / 2, h / 2
        self.tht = d["type"] == "thru_hole"
        self.rot = rot
        self.local = d


def build_pads():
    pads = []
    for ref, (fp, val, lcsc, kx, ky, rot, nets) in PARTS.items():
        if ref == "J1":
            for d in get_pads(fp):
                p = int(d["name"])
                # KiCad 的 2x6 封装:奇数脚在左列,偶数脚在右列,逐行向下
                cx, cy = j4_pos(p)
                pads.append(Pad(ref, d, 0, 0, 0, J4_NETS.get(p)))
                pads[-1].cx, pads[-1].cy = cx, cy
            continue
        if ref == "J2":
            for d in get_pads(fp):
                n = int(d["name"])
                # 座子转了 180°,焊盘编号和屏的 FPC 脚号上下相反:焊盘 n 接 FPC 25-n 脚
                pin = 25 - n if n <= 24 else None
                pads.append(Pad(ref, d, kx, ky, rot, FPC_NETS.get(pin)))
                pads[-1].fpc = pin
            continue
        for d in get_pads(fp):
            pads.append(Pad(ref, d, kx, ky, rot, nets.get(d["name"])))
    return pads


# ---------------------------------------------------------------- 布线
NI, NJ = int(round(BOARD_W / GRID)), int(round(BOARD_H / GRID))


def cx_of(i):
    return G0 + GRID * i


def idx_range(lo, hi, n):
    """格点中心严格落在 (lo, hi) 内的下标范围(边界上的格点不算,
    这样恰好满足最小间距的线也算合法)。"""
    a = max(0, int(math.floor((lo - G0) / GRID + 1e-6)) + 1)
    b = min(n - 1, int(math.ceil((hi - G0) / GRID - 1e-6)) - 1)
    return a, b


class Router:
    def __init__(self, pads, netids):
        self.netids = netids
        self.occT = np.zeros((2, NI, NJ), dtype=np.int16)
        self.occV = np.zeros((2, NI, NJ), dtype=np.int16)
        self.tracks = []   # (layer, x0,y0,x1,y1, net)
        self.vias = []     # (x,y,net)
        self.pads = pads
        self.mt = CL + W / 2
        self.mv = CL + VIA_D / 2
        self._edges()
        self._holes()
        for p in pads:
            self._pad(p)
        self._pad_exact(pads)
        # 过孔不落在任何焊盘上(同网络也不行):孔没有塞孔,回流时焊锡会漏进去
        self.novia = np.zeros((NI, NJ), dtype=bool)
        for p in pads:
            m = VIA_D / 2 + VIA_PAD_GAP
            i0, i1 = idx_range(p.cx - p.hw - m, p.cx + p.hw + m, NI)
            j0, j1 = idx_range(p.cy - p.hh - m, p.cy + p.hh + m, NJ)
            if i0 <= i1 and j0 <= j1:
                self.novia[i0:i1 + 1, j0:j1 + 1] = True

    def _mark(self, arr, layer, x0, y0, x1, y1, net):
        i0, i1 = idx_range(x0, x1, NI)
        j0, j1 = idx_range(y0, y1, NJ)
        if i0 > i1 or j0 > j1:
            return
        s = arr[layer, i0:i1 + 1, j0:j1 + 1]
        if net < 0:
            s[:] = -1
        else:
            s[(s != 0) & (s != net)] = -1
            s[s == 0] = net

    def _edges(self):
        m = EDGE_CL + W / 2
        mv = EDGE_CL + VIA_D / 2
        for layer in (0, 1):
            for arr, mm in ((self.occT, m), (self.occV, mv)):
                self._mark(arr, layer, -1, -1, BOARD_X0 + mm, BOARD_H + 1, -1)
                self._mark(arr, layer, BOARD_W - mm, -1, BOARD_W + 1, BOARD_H + 1, -1)
                self._mark(arr, layer, -1, -1, BOARD_W + 1, mm, -1)
                self._mark(arr, layer, -1, BOARD_H - mm, BOARD_W + 1, BOARD_H + 1, -1)

    def _holes(self):
        for (hx, hy) in HOLES:
            for arr, extra in ((self.occT, W / 2), (self.occV, VIA_D / 2)):
                R = HOLE_D / 2 + HOLE_CL + extra
                for layer in (0, 1):
                    i0, i1 = idx_range(hx - R, hx + R, NI)
                    j0, j1 = idx_range(hy - R, hy + R, NJ)
                    for i in range(i0, i1 + 1):
                        for j in range(j0, j1 + 1):
                            if math.hypot(cx_of(i) - hx, cx_of(j) - hy) <= R:
                                arr[layer, i, j] = -1

    def _pad(self, p):
        net = self.netids.get(p.net, -1) if p.net else -1
        layers = (0, 1) if p.tht else (0,)
        for layer in layers:
            self._mark(self.occT, layer, p.cx - p.hw - self.mt, p.cy - p.hh - self.mt,
                       p.cx + p.hw + self.mt, p.cy + p.hh + self.mt, net)
            self._mark(self.occV, layer, p.cx - p.hw - self.mv, p.cy - p.hh - self.mv,
                       p.cx + p.hw + self.mv, p.cy + p.hh + self.mv, net)
        if p.tht:  # 过孔不能打在通孔焊盘的另一层位置上
            pass

    def _pad_exact(self, pads):
        for p in pads:
            net = self.netids.get(p.net, -1) if p.net else -1
            layers = (0, 1) if p.tht else (0,)
            for layer in layers:
                i0, i1 = idx_range(p.cx - p.hw, p.cx + p.hw, NI)
                j0, j1 = idx_range(p.cy - p.hh, p.cy + p.hh, NJ)
                if i0 <= i1 and j0 <= j1:
                    self.occT[layer, i0:i1 + 1, j0:j1 + 1] = net

    def pad_cells(self, p, layer):
        i0, i1 = idx_range(p.cx - p.hw, p.cx + p.hw, NI)
        j0, j1 = idx_range(p.cy - p.hh, p.cy + p.hh, NJ)
        return [(layer, i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]

    def add_track(self, layer, x0, y0, x1, y1, net):
        self.tracks.append((layer, x0, y0, x1, y1, net))
        mt = CL + W
        mv = CL + W / 2 + VIA_D / 2
        # 斜线分成小段标记占用:整条的外接矩形太大,会把斜线旁的空地也算成占用
        n = max(1, int(math.ceil(min(abs(x1 - x0), abs(y1 - y0)) / 0.2)))
        for k in range(n):
            ax, bx = x0 + (x1 - x0) * k / n, x0 + (x1 - x0) * (k + 1) / n
            ay, by = y0 + (y1 - y0) * k / n, y0 + (y1 - y0) * (k + 1) / n
            lx, hx = min(ax, bx), max(ax, bx)
            ly, hy = min(ay, by), max(ay, by)
            self._mark(self.occT, layer, lx - mt, ly - mt, hx + mt, hy + mt, net)
            self._mark(self.occV, layer, lx - mv, ly - mv, hx + mv, hy + mv, net)

    def add_via(self, x, y, net):
        self.vias.append((x, y, net))
        mt = CL + VIA_D / 2 + W / 2
        mv = CL + VIA_D
        for layer in (0, 1):
            self._mark(self.occT, layer, x - mt, y - mt, x + mt, y + mt, net)
            self._mark(self.occV, layer, x - mv, y - mv, x + mv, y + mv, net)

    # --- A*(8 方向,45° 斜线;外接矩形膨胀对斜线偏保守)
    def route_cells(self, net, src_cells, dst_cells, box_mm=None, src_dir=None, dst_dir=None):
        occT, occV = self.occT, self.occV
        dst = set(dst_cells)
        ti = sum(c[1] for c in dst) / len(dst)
        tj = sum(c[2] for c in dst) / len(dst)
        ri = (max(c[1] for c in dst) - min(c[1] for c in dst)) / 2
        rj = (max(c[2] for c in dst) - min(c[2] for c in dst)) / 2
        if box_mm is not None:
            allc = list(src_cells) + list(dst)
            m = int(box_mm / GRID)
            bi0 = max(0, min(c[1] for c in allc) - m)
            bi1 = min(NI - 1, max(c[1] for c in allc) + m)
            bj0 = max(0, min(c[2] for c in allc) - m)
            bj1 = min(NJ - 1, max(c[2] for c in allc) + m)
        else:
            bi0, bi1, bj0, bj1 = 0, NI - 1, 0, NJ - 1

        def h(i, j):
            dx = max(0.0, abs(i - ti) - ri)
            dy = max(0.0, abs(j - tj) - rj)
            return max(dx, dy) + 0.414 * min(dx, dy)

        INF = 1e9
        dist = np.full((2, NI, NJ, 9), INF, dtype=np.float32)
        prev = {}
        pq = []
        src_dir = src_dir or {}
        dst_dir = dst_dir or {}
        for (l, i, j) in src_cells:
            d0 = src_dir.get((l, i, j), 8)
            dist[l, i, j, d0] = 0
            heapq.heappush(pq, (h(i, j), 0.0, l, i, j, d0))
        dirs = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))
        # 转角不超过 45°(不出现直角和锐角)
        turn_ok = [[(a[0] * b[0] + a[1] * b[1]) / (math.hypot(*a) * math.hypot(*b)) >= 0.7 for b in dirs] for a in dirs]
        BEND, VIA = 0.5, 12.0
        found = None
        while pq:
            f, g, l, i, j, d = heapq.heappop(pq)
            if g > dist[l, i, j, d]:
                continue
            if (l, i, j) in dst and ((l, i, j) not in dst_dir or d in dst_dir[(l, i, j)]):
                found = (l, i, j, d)
                break
            for nd, (di, dj) in enumerate(dirs):
                if d != 8 and not turn_ok[d][nd]:
                    continue
                ni, nj = i + di, j + dj
                if not (bi0 <= ni <= bi1 and bj0 <= nj <= bj1):
                    continue
                o = occT[l, ni, nj]
                if o != 0 and o != net:
                    continue
                if nd >= 4:
                    a1 = occT[l, i + di, j]
                    a2 = occT[l, i, j + dj]
                    if (a1 != 0 and a1 != net) or (a2 != 0 and a2 != net):
                        continue
                step = 1.414 if nd >= 4 else 1.0
                ng = g + step + (BEND if (d != 8 and d != nd) else 0.0) + (0.1 if l else 0.0)
                if ng < dist[l, ni, nj, nd]:
                    dist[l, ni, nj, nd] = ng
                    prev[(l, ni, nj, nd)] = (l, i, j, d)
                    heapq.heappush(pq, (ng + h(ni, nj), ng, l, ni, nj, nd))
            o0, o1 = occV[0, i, j], occV[1, i, j]
            if not self.novia[i, j] and (o0 == 0 or o0 == net) and (o1 == 0 or o1 == net):
                ol = 1 - l
                t = occT[ol, i, j]
                if t == 0 or t == net:
                    ng = g + VIA
                    if ng < dist[ol, i, j, 8]:
                        dist[ol, i, j, 8] = ng
                        prev[(ol, i, j, 8)] = (l, i, j, d)
                        heapq.heappush(pq, (ng + h(i, j), ng, ol, i, j, 8))
        if not found:
            return None
        path = []
        cur = found
        while cur in prev:
            path.append(cur)
            cur = prev[cur]
        path.append(cur)
        path.reverse()
        return path

    def commit(self, net, path):
        cells = [(l, i, j) for (l, i, j, _) in path]
        # 去重相邻重复(过孔处同一格两层)
        segs = []
        k = 0
        while k < len(cells) - 1:
            l, i, j = cells[k]
            l2, i2, j2 = cells[k + 1]
            if (i, j) == (i2, j2) and l != l2:
                self.add_via(cx_of(i), cx_of(j), net)
                k += 1
                continue
            # 沿直线延伸
            di, dj = i2 - i, j2 - j
            e = k + 1
            while e + 1 < len(cells):
                l3, i3, j3 = cells[e + 1]
                if l3 == l and i3 - cells[e][1] == di and j3 - cells[e][2] == dj:
                    e += 1
                else:
                    break
            le, ie, je = cells[e]
            self.add_track(l, cx_of(i), cx_of(j), cx_of(ie), cx_of(je), net)
            k = e
        return cells


DEFAULT_ORDER = ["SCK", "MOSI", "CS", "DC", "RST", "BUSY", "VCOM", "PREVGL", "VSL", "PREVGH", "VSH1",
                 "VPP", "VDD", "3V3", "GDR", "RESE", "VSH2", "N", "X"]   # GND 不在这里:B.Cu 整面铺铜,焊盘各打一个过孔


def snap(v):
    return G0 + GRID * round((v - G0) / GRID)


# 绕上去的两条线顶端的斜线长度;两条保持平行
TOP_C = {2: 5.7, 3: 5.0}
# 接电容的脚:FPC 脚 -> (对接的电容, 斜线起点 x)。起点从上到下依次靠右,斜线之间保持间距。
# 23、21(PREVGL、PREVGH)的电容 C11、C5 在右边一列,y 取在 C12/C10、C10/C9 的缝里,出线穿过缝直达
CAP_PINS = {n: (ref, x0 + LSHIFT) for n, (ref, x0) in {24: ("C12", 8.2), 23: ("C11", 8.4), 22: ("C10", 8.6), 21: ("C5", 8.8), 20: ("C9", 9.0),
            19: ("C13", 9.2), 18: ("C7", 9.4), 5: ("C2", 9.55)}.items()}
# 出线要比 STUB_X 伸得远的脚:BUSY 水平走过 C2 右侧再下行,VSH2 才能在正面直连 C2
LONG_STUBS = {9: 14.55 + LSHIFT}   # 要落在布线格点上(G0 + GRID 的整数倍)
CHAMFER = 0.6   # 底端拐角的斜角,45°,不出现直角
LEFT_ROWS = {2: 3.95, 3: 5.25}   # 从座子下面往左穿出、再绕上去的 FPC 脚 -> 水平排的 y(和 Q1 的 1、2 脚对齐,直着接入),最靠下的脚在最外、排最高


def fanout_plan(pads):
    """FPC 每个用到的脚预置一条出线(键是 FPC 脚号)。默认水平朝右(远离板边)引出到 x=STUB_X;
    LEFT_ROWS 里的脚(GDR、RESE)从座子下面往左穿出、嵌套地绕上去,避开中间的信号走廊;
    接电容的脚按 CAP_PINS 直接引到电容上。
    嵌套规则:脚越靠下,竖线越靠外(x 越小)、排越高(y 越小),这样互不交叉。"""
    j2 = {p.fpc: p for p in pads if p.ref == "J2" and p.net}
    plan = {}
    for n, p in j2.items():
        if n not in LEFT_ROWS and n not in CAP_PINS and n != 16:
            plan[n] = [(p.cx, p.cy), (LONG_STUBS.get(n, STUB_X), p.cy)]

    def pad1_x(ref):            # 0603 的 1 脚(左焊盘)里偏左的位置
        return PARTS[ref][3] - 0.975

    for n, (ref, x0) in CAP_PINS.items():
        p, y = j2[n], PARTS[ref][4]
        plan[n] = [(p.cx, p.cy), (x0, p.cy), (x0 + abs(y - p.cy), y), (pad1_x(ref), y)]
    # 电容和焊脚同高时会出现重复点,去掉,免得生成 0 长度的线段
    plan = {n: [q for i, q in enumerate(pts) if i == 0 or math.dist(q, pts[i - 1]) > 1e-3] for n, pts in plan.items()}
    # 16 脚(3V3)斜着并入 15 脚的出线,两脚本来就是同一网络
    if 15 in j2 and 16 in j2:
        a, b = j2[16], j2[15]
        plan[16] = [(a.cx, a.cy), (a.cx + 1.0, a.cy), (a.cx + 1.5, b.cy)]
    outer_first = sorted((n for n in LEFT_ROWS if n in j2), key=lambda n: -j2[n].cy)
    for idx, n in enumerate(outer_first):
        p = j2[n]
        kt = snap(p.cx - 4.7 + 0.5 * idx)   # 竖线走在固定焊盘的插线口一侧(固定焊盘 3.3 深,和信号焊盘之间没有空隙可走)
        row, c = LEFT_ROWS[n], CHAMFER
        c2 = TOP_C[n]
        plan[n] = [(p.cx, p.cy), (kt + c, p.cy), (kt, p.cy - c), (kt, row + c2), (kt + c2, row), (15.25 + LSHIFT, row)]
    return plan


def seg_cells(pts):
    cells = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(1, int(round(max(abs(x1 - x0), abs(y1 - y0)) / GRID)))
        for k in range(n + 1):
            x = x0 + (x1 - x0) * k / n
            y = y0 + (y1 - y0) * k / n
            cells.append((0, int(round((x - G0) / GRID)), int(round((y - G0) / GRID))))
    return cells


def route_once(pads, netids, order, verbose=False):
    r = Router(pads, netids)
    bynet = {}
    for p in pads:
        if p.net:
            bynet.setdefault(p.net, []).append(p)
    # 预置出线
    stub = {}   # (ref, pad) -> cells
    for n, pts in fanout_plan(pads).items():
        pad = next(p for p in pads if p.ref == "J2" and p.fpc == n)
        nid = netids[pad.net]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            r.add_track(0, x0, y0, x1, y1, nid)
        if n != 16:
            cs = seg_cells(pts)
            # 出线停在电容焊盘里的:后续从焊盘外最近的一点接出,过孔才有地方放
            while len(cs) > 1 and r.novia[cs[-1][1], cs[-1][2]]:
                cs.pop()
            stub[("J2", pad.d["name"])] = cs
    failed = []
    # GND:每个 SMD 焊盘接一个过孔到 B.Cu 铺铜(通孔焊盘直接接铺铜)
    gid = netids["GND"]
    for p in bynet.get("GND", []):
        if p.tht:
            continue
        st = stub.get((p.ref, p.d["name"]))
        cs = [st[-1]] if st else r.pad_cells(p, 0)
        ci = st[-1][1] if st else int(round((p.cx - G0) / GRID))
        cj = st[-1][2] if st else int(round((p.cy - G0) / GRID))
        R = 90
        dst = []
        for i in range(max(0, ci - R), min(NI, ci + R)):
            for j in range(max(0, cj - R), min(NJ, cj + R)):
                if not r.novia[i, j] and all(r.occV[l, i, j] in (0, gid) and r.occT[l, i, j] in (0, gid) for l in (0, 1)):
                    dst.append((0, i, j))
        path = r.route_cells(gid, cs, dst, box_mm=6, src_dir={st[-1]: 0} if st else None) if dst else None
        if not path:
            failed.append(("GND", p.ref, p.d["name"]))
            continue
        r.commit(gid, path)
        _, i, j, _ = path[-1]
        r.add_via(cx_of(i), cx_of(j), gid)
    for name in order:
        plist = [p for p in bynet.get(name, []) if not (p.ref == "J2" and p.fpc == 16)]
        if len(plist) < 2:
            continue
        nid = netids[name]
        # 有预置出线的焊盘,把出线当作它的"焊盘"
        def cells_of(p):
            st = stub.get((p.ref, p.d["name"]))
            if st:       # 有出线的脚:只从出线末端(朝右)接出,不从中间或焊盘上岔出
                return [st[-1]]
            c = []
            for l in ((0, 1) if p.tht else (0,)):
                c += r.pad_cells(p, l)
            return c

        def dirs_of(plist_):
            sd, dd = {}, {}
            for p in plist_:
                st = stub.get((p.ref, p.d["name"]))
                if st:
                    sd[st[-1]] = 0            # 出线末端朝 +x
                    dd[st[-1]] = {1, 6, 7}    # 到达时必须朝 -x(或 ±45°)
            return sd, dd
        first = plist[0]
        tree = cells_of(first)
        rest = plist[1:]
        while rest:
            def dd(p):
                cs = cells_of(p)
                return min(abs(cx_of(a[1]) - cx_of(b[1])) + abs(cx_of(a[2]) - cx_of(b[2]))
                           for a in cs[::4] or cs for b in tree[::6] or tree)
            rest.sort(key=dd)
            tgt = rest.pop(0)
            dst = cells_of(tgt)
            sd, _ = dirs_of(plist)
            _, dd = dirs_of([tgt])
            path = (r.route_cells(nid, tree, dst, box_mm=10, src_dir=sd, dst_dir=dd)
                    or r.route_cells(nid, tree, dst, src_dir=sd, dst_dir=dd))
            if not path:
                failed.append((name, tgt.ref, tgt.d["name"]))
                continue
            cells = r.commit(nid, path)
            tree += cells + dst
            if verbose:
                print(f"  {name}: -> {tgt.ref}.{tgt.d['name']} ok ({len(path)} cells)", file=sys.stderr)
    return r, failed


def route_all(pads, netids, tries=4):
    order = list(DEFAULT_ORDER)
    best = None
    for t in range(tries):
        r, failed = route_once(pads, netids, order, verbose=(t == 0))
        names = []
        for n, *_ in failed:
            if n not in names:
                names.append(n)
        print(f"try {t}: failed={failed}", file=sys.stderr)
        if best is None or len(failed) < len(best[1]):
            best = (r, failed)
        if not failed:
            break
        order = names + [n for n in order if n not in names]
    return best



def _in_pad(p, x, y, shrink=0.0):
    return abs(x - p.cx) <= p.hw - shrink + 1e-6 and abs(y - p.cy) <= p.hh - shrink + 1e-6


def postprocess(router, pads, netids):
    """1) 走线末端落在圆形通孔焊盘的方形外框角上、却不在圆内时,补一段到焊盘中心;
    2) 反复剪掉只有一端连着东西的死头线(预置出线排里没用上的部分)。"""
    inv = {v: k for k, v in netids.items()}
    tr = router.tracks
    # 1
    extra = []
    for (layer, x0, y0, x1, y1, net) in tr:
        for (x, y) in ((x0, y0), (x1, y1)):
            for p in pads:
                if p.tht and p.net == inv[net] and _in_pad(p, x, y):
                    r = min(p.hw, p.hh)
                    if math.hypot(x - p.cx, y - p.cy) > r - 0.05:
                        extra.append((layer, x, y, p.cx, p.cy, net))
    tr.extend(extra)

    def key(x, y):
        return (round(x, 2), round(y, 2))

    # 端点落在同网同层另一条线中间(T 型连接)时,先把那条线拆成两段
    changed = True
    while changed:
        changed = False
        for t in list(tr):
            layer, x0, y0, x1, y1, net = t
            for (x, y) in ((x0, y0), (x1, y1)):
                for u in list(tr):
                    if u is t or u[0] != layer or u[5] != net:
                        continue
                    ux0, uy0, ux1, uy1 = u[1:5]
                    if key(x, y) in (key(ux0, uy0), key(ux1, uy1)):
                        continue
                    cr = (ux1 - ux0) * (y - uy0) - (uy1 - uy0) * (x - ux0)
                    dot = (x - ux0) * (ux1 - ux0) + (y - uy0) * (uy1 - uy0)
                    ln2 = (ux1 - ux0) ** 2 + (uy1 - uy0) ** 2
                    if ln2 > 0 and abs(cr) / math.sqrt(ln2) < 0.005 and 0 < dot < ln2:
                        tr.remove(u)
                        tr.append((layer, ux0, uy0, x, y, net))
                        tr.append((layer, x, y, ux1, uy1, net))
                        changed = True
                        break
                if changed:
                    break
            if changed:
                break

    removed = 0
    while True:
        deg = {}
        for (layer, x0, y0, x1, y1, net) in tr:
            for e in (key(x0, y0), key(x1, y1)):
                deg[(layer, e)] = deg.get((layer, e), 0) + 1
        via_pts = {key(x, y) for (x, y, n) in router.vias}

        def anchored(layer, x, y, net):
            if key(x, y) in via_pts:
                return True
            for p in pads:
                if p.net == inv[net] and (layer == 0 or p.tht) and _in_pad(p, x, y):
                    return True
            return False

        keep = []
        changed = False
        for t in tr:
            layer, x0, y0, x1, y1, net = t
            dangling = False
            for (x, y) in ((x0, y0), (x1, y1)):
                if deg[(layer, key(x, y))] == 1 and not anchored(layer, x, y, net):
                    dangling = True
            if dangling:
                changed = True
                removed += 1
            else:
                keep.append(t)
        tr[:] = keep
        if not changed:
            break
    print(f"postprocess: +{len(extra)} pad links, -{removed} dangling segments", file=sys.stderr)

def _seg_point(a, b, p):
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln2 = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ln2)) if ln2 else 0.0
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _clear(a, b, layer, net, router, pads, name):
    """线段 a-b 和异网的焊盘、过孔、走线是否满足间距(按 0.02 mm 采样)。"""
    n = max(1, int(math.dist(a, b) / 0.02))
    pts = [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]
    need = CL + W / 2 - 1e-3
    for p in pads:
        if p.net == name or (layer == 1 and not p.tht):
            continue
        for (x, y) in pts:
            if p.tht and p.d["shape"] == "circle":
                d = math.hypot(x - p.cx, y - p.cy) - p.hw
            else:
                d = math.hypot(max(0.0, abs(x - p.cx) - p.hw), max(0.0, abs(y - p.cy) - p.hh))
            if d < need:
                return False
    for (vx, vy, vn) in router.vias:
        if vn != net and _seg_point(a, b, (vx, vy)) < need + VIA_D / 2:
            return False
    for (l, x0, y0, x1, y1, n2) in router.tracks:
        if l == layer and n2 != net and any(_seg_point((x0, y0), (x1, y1), q) < CL + W - 1e-3 for q in pts):
            return False
    return True


def bevel_corners(router, pads, netids, size=0.8):
    """布线器只限制相邻两步转 45°,两个 45° 紧挨着时看起来仍是直角。找出这样的拐角
    (两条直线段互相垂直,中间至多隔着很短的线段),改成一条长斜线。"""
    inv = {v: k for k, v in netids.items()}
    tr = router.tracks
    short = 0.35

    def key(p):
        return (round(p[0], 3), round(p[1], 3))

    def adjacency():
        adj = {}
        for i, (layer, x0, y0, x1, y1, net) in enumerate(tr):
            a, b = (x0, y0), (x1, y1)
            adj.setdefault((layer, key(a)), []).append((i, b))
            adj.setdefault((layer, key(b)), []).append((i, a))
        return adj

    def find():
        adj = adjacency()
        for i, (layer, x0, y0, x1, y1, net) in enumerate(tr):
            for s, e in (((x0, y0), (x1, y1)), ((x1, y1), (x0, y0))):
                if math.dist(s, e) <= short:
                    continue
                used, node, prev = [i], e, i
                while len(adj[(layer, key(node))]) == 2:
                    j, other = next(x for x in adj[(layer, key(node))] if x[0] != prev)
                    used.append(j)
                    if math.dist(node, other) > short:
                        u = ((e[0] - s[0]) / math.dist(s, e), (e[1] - s[1]) / math.dist(s, e))
                        v = ((other[0] - node[0]) / math.dist(node, other), (other[1] - node[1]) / math.dist(node, other))
                        if abs(u[0] * v[0] + u[1] * v[1]) < 0.01:
                            yield layer, net, used, s, e, node, other, u, v
                        break
                    node, prev = other, j

    done, left = 0, []
    while True:
        for layer, net, used, s, e, node, other, u, v in find():
            # 两条直线的交点 k
            t = (node[0] - s[0]) * u[0] + (node[1] - s[1]) * u[1]
            k = (s[0] + u[0] * t, s[1] + u[1] * t)
            room = min(math.dist(s, k), math.dist(k, other))
            d = min(size, room)
            old = [tr[i] for i in used]
            tr[:] = [t_ for i, t_ in enumerate(tr) if i not in used]
            while d >= 0.3:
                a = (k[0] - u[0] * d, k[1] - u[1] * d)
                b = (k[0] + v[0] * d, k[1] + v[1] * d)
                new = [(p, q) for p, q in ((s, a), (a, b), (b, other)) if math.dist(p, q) > 1e-3]
                if all(_clear(p, q, layer, net, router, pads, inv[net]) for p, q in new if (p, q) == (a, b)):
                    break
                d -= 0.1
            if d >= 0.3:
                tr.extend((layer, p[0], p[1], q[0], q[1], net) for p, q in new)
                done += 1
                break
            tr.extend(old)
            left.append((inv[net], key(k)))
        else:
            break
        left = []
    print(f"bevel: {done} corners", file=sys.stderr)
    if left:
        raise SystemExit(f"这些直角放不下斜角:{sorted(set(left))}")


# ---------------------------------------------------------------- 输出 KiCad
def f(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


def A(kx, ky):
    return OX + kx, OY + ky


def pad_sexp(p, netids, fx, fy, rot):
    d = p.d
    lx, ly = d["x"], d["y"]
    at = f"(at {f(lx)} {f(ly)} {f(rot) if rot else 0})"
    net = f'(net {netids[p.net]} "{p.net}")' if p.net else ""
    if p.tht:
        shp = "circle" if d["shape"] == "circle" else ("oval" if d["shape"] == "oval" else "rect")
        return (f'(pad "{d["name"]}" thru_hole {shp} {at} (size {f(d["w"])} {f(d["h"])}) '
                f'(drill {f(d["drill"])}) (layers "*.Cu" "*.Mask") (remove_unused_layers no) {net} (uuid "{uid()}"))')
    shp = d["shape"]
    extra = f" (roundrect_rratio {f(d['rratio'])})" if shp == "roundrect" else ""
    return (f'(pad "{d["name"]}" smd {shp} {at} (size {f(d["w"])} {f(d["h"])}) '
            f'(layers "F.Cu" "F.Mask" "F.Paste"){extra} {net} (uuid "{uid()}"))')


def fp_sexp(ref, netids, pads):
    fp, val, lcsc, kx, ky, rot, nets = PARTS[ref]
    if ref == "J1":
        kx, ky, rot = 0, 0, 0
    ax, ay = A(kx, ky)
    my = [p for p in pads if p.ref == ref]
    body = []
    for p in my:
        if ref == "J1":
            # 排母焊盘本地坐标 = 绝对位置减去封装原点;封装原点取 pin 1
            pass
        body.append(pad_sexp(p, netids, ax, ay, rot))
    return ax, ay, rot, body, val


LABEL_H = 1.0
LABEL_MARGIN = 0.3        # 丝印到焊盘的最小间距
# 电容列的编号固定在元件左右两侧交替放(-1 左,1 右),同一侧相邻编号间距翻倍,不会挤在一起
LABEL_SIDE = {"C12": -1, "C11": 1, "C10": -1, "C5": 1, "C9": -1, "C13": 1, "C7": -1}


def place_labels(pads):
    """为每个元件找一个放编号的位置:先试元件的右、上、下、左,再试四个角,不行就逐步拉远;
    不能压任何焊盘、固定孔、标题文字,也不能出板。返回 {ref: (x, y)}(文字中心,F 面坐标)。"""
    m = LABEL_MARGIN
    obstacles = [(p.cx - p.hw - m, p.cy - p.hh - m, p.cx + p.hw + m, p.cy + p.hh + m) for p in pads]
    for (hx, hy) in HOLES:
        r = HOLE_D / 2 + 0.6
        obstacles.append((hx - r, hy - r, hx + r, hy + r))
    obstacles.append((TITLE_X - 10.5, 1.6 - 0.7, TITLE_X + 10.5, 1.6 + 0.7))   # 标题 matter-tbr e-paper v1
    placed = {}

    def free(cx, cy, w):
        x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - LABEL_H / 2, cy + LABEL_H / 2
        if x0 < BOARD_X0 + 0.8 or x1 > BOARD_W - 0.8 or y0 < 0.8 or y1 > BOARD_H - 0.8:
            return False
        return not any(x0 < b[2] and x1 > b[0] and y0 < b[3] and y1 > b[1] for b in obstacles)

    # 固定侧边的先放,其余编号避开它们
    for ref in sorted(PARTS, key=lambda r: r not in LABEL_SIDE):
        mine = [p for p in pads if p.ref == ref]
        x0 = min(p.cx - p.hw for p in mine)
        x1 = max(p.cx + p.hw for p in mine)
        y0 = min(p.cy - p.hh for p in mine)
        y1 = max(p.cy + p.hh for p in mine)
        w = len(ref) * 1.0 + 0.2
        gap = m + 0.05
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        chosen = None
        if ref in LABEL_SIDE:
            side = LABEL_SIDE[ref]
            cx = (x1 + gap + w / 2) if side > 0 else (x0 - gap - w / 2)
            if not free(cx, my, w):
                raise SystemExit(f"{ref} 的丝印按 LABEL_SIDE 放不下")
            chosen = (cx, my)
        for extra in [] if chosen else [i * 0.2 for i in range(0, 16)]:
            for (cx, cy) in ((x1 + gap + w / 2 + extra, my), (mx, y0 - gap - LABEL_H / 2 - extra),
                             (mx, y1 + gap + LABEL_H / 2 + extra), (x0 - gap - w / 2 - extra, my),
                             (x1 + gap + w / 2 + extra, y1 + gap + LABEL_H / 2 + extra),
                             (x1 + gap + w / 2 + extra, y0 - gap - LABEL_H / 2 - extra),
                             (x0 - gap - w / 2 - extra, y1 + gap + LABEL_H / 2 + extra),
                             (x0 - gap - w / 2 - extra, y0 - gap - LABEL_H / 2 - extra)):
                if free(cx, cy, w):
                    chosen = (cx, cy)
                    break
            if chosen:
                break
        if chosen is None:
            raise SystemExit(f"找不到 {ref} 的丝印位置")
        placed[ref] = chosen
        w2 = w / 2
        obstacles.append((chosen[0] - w2 - 0.1, chosen[1] - LABEL_H / 2 - 0.1, chosen[0] + w2 + 0.1, chosen[1] + LABEL_H / 2 + 0.1))
    return placed


def write_pcb(pads, router, netids, outdir):
    L = []
    L.append('(kicad_pcb (version 20241229) (generator "gen_board.py") (generator_version "1.0")')
    L.append('  (general (thickness 1.6) (legacy_teardrops no))')
    L.append('  (paper "A4")')
    L.append('  (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (9 "F.Adhes" user "F.Adhesive") (11 "B.Adhes" user "B.Adhesive") '
             '(13 "F.Paste" user) (15 "B.Paste" user) (5 "F.SilkS" user "F.Silkscreen") (7 "B.SilkS" user "B.Silkscreen") '
             '(1 "F.Mask" user) (3 "B.Mask" user) (17 "Dwgs.User" user "User.Drawings") (19 "Cmts.User" user "User.Comments") '
             '(25 "Edge.Cuts" user) (27 "Margin" user) (31 "F.CrtYd" user "F.Courtyard") (29 "B.CrtYd" user "B.Courtyard") '
             '(35 "F.Fab" user) (33 "B.Fab" user))')
    ax0, ay0 = A(BOARD_X0, BOARD_H)   # Gerber/钻孔/CPL 的原点:板子左下角
    L.append(f'  (setup (pad_to_mask_clearance 0) (aux_axis_origin {f(ax0)} {f(ay0)}) '
             f'(pcbplotparams (layerselection 0x00010fc_ffffffff) (outputformat 1) (outputdirectory "")))')
    L.append('  (net 0 "")')
    for n, i in sorted(netids.items(), key=lambda kv: kv[1]):
        L.append(f'  (net {i} "{n}")')

    # 器件
    for ref in PARTS:
        fp, val, lcsc, kx, ky, rot, nets = PARTS[ref]
        my = [p for p in pads if p.ref == ref]
        if ref == "J1":
            # 以 pin1 为封装原点
            kx, ky = my[0].cx, my[0].cy
            rot = 0
        ax, ay = A(kx, ky)
        L.append(f'  (footprint "{fp}" (layer "F.Cu") (uuid "{uid()}") (at {f(ax)} {f(ay)} {f(rot) if rot else 0})')
        L.append(f'    (property "Reference" "{ref}" (at 0 -2.2 0) (layer "F.Fab") (uuid "{uid()}") '
                 f'(effects (font (size 0.8 0.8) (thickness 0.15))))')
        L.append(f'    (property "Value" "{val}" (at 0 2.2 0) (layer "F.Fab") (uuid "{uid()}") '
                 f'(effects (font (size 0.8 0.8) (thickness 0.15))))')
        L.append(f'    (property "LCSC" "{lcsc}" (at 0 0 0) (layer "F.Fab") (hide yes) (uuid "{uid()}") '
                 f'(effects (font (size 1 1) (thickness 0.15))))')
        L.append('    (attr %s)' % ("through_hole" if my[0].tht else "smd"))
        for p in my:
            if ref == "J1":
                # 排母:本地坐标 = 绝对位置 - pin1 位置(无旋转)
                d = dict(p.d)
                d["x"], d["y"] = p.cx - kx, p.cy - ky
                q = Pad(ref, d, 0, 0, 0, p.net)
                q.tht = True
                L.append("    " + pad_sexp(q, netids, ax, ay, 0))
            else:
                L.append("    " + pad_sexp(p, netids, ax, ay, rot))
        L.append("  )")

    # B.Cu 整面 GND 铺铜
    m = 0.4
    pts = [A(BOARD_X0 + m, m), A(BOARD_W - m, m), A(BOARD_W - m, BOARD_H - m), A(BOARD_X0 + m, BOARD_H - m)]
    L.append(f'  (zone (net {netids["GND"]}) (net_name "GND") (layer "B.Cu") (uuid "{uid()}") (hatch edge 0.5) '
             f'(connect_pads (clearance 0.25)) (min_thickness 0.2) (filled_areas_thickness no) '
             f'(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.4)) '
             f'(polygon (pts {" ".join(f"(xy {f(x)} {f(y)})" for x, y in pts)})))')

    # 走线
    for (layer, x0, y0, x1, y1, net) in router.tracks:
        a0 = A(x0, y0)
        a1 = A(x1, y1)
        L.append(f'  (segment (start {f(a0[0])} {f(a0[1])}) (end {f(a1[0])} {f(a1[1])}) (width {f(W)}) '
                 f'(layer "{"F.Cu" if layer == 0 else "B.Cu"}") (net {net}) (uuid "{uid()}"))')
    for (x, y, net) in router.vias:
        a = A(x, y)
        L.append(f'  (via (at {f(a[0])} {f(a[1])}) (size {f(VIA_D)}) (drill {f(VIA_DR)}) (layers "F.Cu" "B.Cu") '
                 f'(net {net}) (uuid "{uid()}"))')

    # 板框(圆角)与 FPC 槽
    def line(x0, y0, x1, y1, layer="Edge.Cuts", w=0.1):
        a, b = A(x0, y0), A(x1, y1)
        L.append(f'  (gr_line (start {f(a[0])} {f(a[1])}) (end {f(b[0])} {f(b[1])}) '
                 f'(stroke (width {w}) (type default)) (layer "{layer}") (uuid "{uid()}"))')

    def arc(sx, sy, mx, my, ex, ey):
        a, m, e = A(sx, sy), A(mx, my), A(ex, ey)
        L.append(f'  (gr_arc (start {f(a[0])} {f(a[1])}) (mid {f(m[0])} {f(m[1])}) (end {f(e[0])} {f(e[1])}) '
                 f'(stroke (width 0.1) (type default)) (layer "Edge.Cuts") (uuid "{uid()}"))')

    r = CORNER_R
    Wd, H = BOARD_W, BOARD_H
    k = r * (1 - math.sqrt(0.5))
    X0 = BOARD_X0
    line(X0 + r, 0, Wd - r, 0)
    line(Wd, r, Wd, H - r)
    line(Wd - r, H, X0 + r, H)
    line(X0, H - r, X0, r)
    arc(Wd - r, 0, Wd - k, k, Wd, r)
    arc(Wd, H - r, Wd - k, H - k, Wd - r, H)
    arc(X0 + r, H, X0 + k, H - k, X0, H - r)
    arc(X0, r, X0 + k, k, X0 + r, 0)

    # 元件编号丝印(F.SilkS):字高 1.0、线宽 0.15(嘉立创的最小值);放在元件旁边不压焊盘的位置
    for ref, (lx, ly) in place_labels(pads).items():
        a = A(lx, ly)
        L.append(f'  (gr_text "{ref}" (at {f(a[0])} {f(a[1])} 0) (layer "F.SilkS") (uuid "{uid()}") '
                 f'(effects (font (size 1 1) (thickness 0.15))))')

    # 固定孔(不镀铜)
    for (hx, hy) in HOLES:
        a = A(hx, hy)
        L.append(f'  (footprint "MountingHole_M2" (layer "F.Cu") (uuid "{uid()}") (at {f(a[0])} {f(a[1])}) (attr exclude_from_pos_files exclude_from_bom)')
        L.append(f'    (pad "" np_thru_hole circle (at 0 0) (size {HOLE_D} {HOLE_D}) (drill {HOLE_D}) (layers "*.Cu" "*.Mask") (uuid "{uid()}"))')
        L.append("  )")

    # B 面丝印:屏幕轮廓(37.32 x 31.8,FPC 在靠近 J4 一侧的短边),和文字
    px0, px1 = SCREEN_X0, SCREEN_X0 + 37.32   # 屏幕在 F 面坐标里的 x 范围,FPC 从左边出来绕到 F 面
    py0, py1 = BOARD_Y1 - 42.9, BOARD_Y1 - 11.1
    for (a, b, c, d) in ((px0, py0, px1, py0), (px1, py0, px1, py1), (px1, py1, px0, py1), (px0, py1, px0, py0)):
        line(a, b, c, d, layer="B.SilkS", w=0.2)
    a = A((px0 + px1) / 2, (py0 + py1) / 2)
    L.append(f'  (gr_text "E-PAPER 1.54 SCREEN" (at {f(a[0])} {f(a[1])} 0) (layer "B.SilkS") (uuid "{uid()}") '
             f'(effects (font (size 1.2 1.2) (thickness 0.2)) (justify mirror)))')
    a = A(24.0, 2.2)
    L.append(f'  (gr_text "FPC WRAPS RIGHT EDGE" (at {f(a[0])} {f(a[1])} 0) (layer "B.SilkS") (uuid "{uid()}") '
             f'(effects (font (size 1 1) (thickness 0.15)) (justify mirror)))')
    a = A(TITLE_X, 1.6)
    L.append(f'  (gr_text "matter-tbr e-paper v1" (at {f(a[0])} {f(a[1])} 0) (layer "F.SilkS") (uuid "{uid()}") '
             f'(effects (font (size 1 1) (thickness 0.15))))')
    L.append(")")
    (Path(outdir) / "epaper.kicad_pcb").write_text("\n".join(L) + "\n")


def write_project(outdir):
    pro = {
        "board": {"design_settings": {"rules": {
            "min_clearance": 0.15, "min_copper_edge_clearance": 0.3, "min_track_width": 0.2,
            "min_via_diameter": 0.5, "min_through_hole_diameter": 0.3, "min_hole_clearance": 0.25,
            "min_hole_to_hole": 0.25, "min_via_annular_width": 0.1, "min_text_height": 0.8,
            "min_text_thickness": 0.12, "min_silk_clearance": 0.0, "min_connection": 0.1}}},
        "net_settings": {"classes": [{
            "name": "Default", "clearance": 0.15, "track_width": 0.25, "via_diameter": 0.6,
            "via_drill": 0.3, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25, "diff_pair_width": 0.2,
            "microvia_diameter": 0.3, "microvia_drill": 0.1, "wire_width": 6, "bus_width": 12,
            "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)"}],
            "meta": {"version": 3}, "net_colors": None, "netclass_assignments": None, "netclass_patterns": []},
        "meta": {"filename": "epaper.kicad_pro", "version": 3},
    }
    (Path(outdir) / "epaper.kicad_pro").write_text(json.dumps(pro, indent=2))


FP_NAMES = {
    "C262643": "FPC-SMD_24P-P0.50_JUSHUO_AFC07-S24ECA-00",
    "C167794": "IND-SMD_L4.0-W4.0_FNR4012S",
    "HDR-2x6": "HDR-TH_12P-P2.54-V-F-R2-C6",
    "R_0603": "R0603", "C_0603": "C0603", "C_1206": "C1206", "SOT-323": "SOT-323", "SOD-123": "SOD-123",
}


# 嘉立创零件库里 3D 模型的 0° 方向和 KiCad 封装不同,贴片时要补的角度(在嘉立创 3D 预览里核对过)。
# J1(C36191,2x6 排母):库里的模型是横着的 6 列 × 2 行,本板的焊盘是 2 列 × 6 行,要转 90°。
# Q1(C469327,SOT-323):预览里方向反了,补 180°。
CPL_ROT_OFFSET = {"J1": 90, "Q1": 180, "J2": 180}


def write_bom_cpl(outdir):
    groups = {}
    for ref, (fp, val, lcsc, *_rest) in PARTS.items():
        groups.setdefault((val, FP_NAMES.get(fp, fp), lcsc), []).append(ref)
    with open(Path(outdir) / "bom.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (val, fp, lcsc), refs in groups.items():
            w.writerow([val, ",".join(sorted(refs, key=lambda s: (s[0], int(s[1:])))), fp, lcsc])
    # CPL:坐标相对板子左下角,y 向上(F 面视角)
    with open(Path(outdir) / "cpl.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for ref, (fp, val, lcsc, kx, ky, rot, nets) in PARTS.items():
            if ref == "J1":
                # 排母几何中心:pin 1 与 pin 12 的中点
                x1, y1 = j4_pos(1)
                x2, y2 = j4_pos(12)
                kx, ky = (x1 + x2) / 2, (y1 + y2) / 2
            rot = (int(rot) + CPL_ROT_OFFSET.get(ref, 0)) % 360
            w.writerow([ref, f"{kx - BOARD_X0:.3f}mm", f"{BOARD_H - ky:.3f}mm", "Top", rot])


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    pads = build_pads()
    names = sorted({p.net for p in pads if p.net})
    netids = {n: i + 1 for i, n in enumerate(names)}
    import hashlib
    import pickle
    src = open(__file__, encoding="utf-8").read()
    route_src = src[src.index("# ---------------------------------------------------------------- 布线"):
                    src.index("def _in_pad")]
    layout = {r: (v[0], v[3], v[4], v[5], v[6]) for r, v in PARTS.items()}   # 不含值和料号
    sig = hashlib.md5(repr((layout, HOLES, HOLE_D, FPC_SHIFT, LSHIFT, STUB_X, BOARD_W, BOARD_X0, BOARD_H, W, CL, FPC_NETS, J4_NETS, route_src)).encode()).hexdigest()
    cache = out / "route.cache"
    router = None
    if cache.exists():
        try:
            c = pickle.loads(cache.read_bytes())
            if c["sig"] == sig:
                router = Router(pads, netids)
                router.tracks, router.vias, failed = c["tracks"], c["vias"], c["failed"]
                print("route: loaded cache", file=sys.stderr)
        except Exception:
            router = None
    if router is None:
        router, failed = route_all(pads, netids)
        cache.write_bytes(pickle.dumps(dict(sig=sig, tracks=router.tracks, vias=router.vias, failed=failed)))
    postprocess(router, pads, netids)
    bevel_corners(router, pads, netids)
    write_pcb(pads, router, netids, out)
    write_bom_cpl(out)
    write_project(out)
    print(f"tracks={len(router.tracks)} vias={len(router.vias)} failed={failed}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
