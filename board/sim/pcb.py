# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
"""读 .kicad_pcb:元件、焊盘(含网络和绝对坐标)、走线、过孔;并算两个焊盘之间沿铜走线的路径长度。"""
import heapq
import math
from dataclasses import dataclass, field

from sexpr import child, children, parse

SNAP = 1000   # 坐标按 1 µm 合并成同一个节点


@dataclass
class Pad:
    num: str
    net: str | None
    x: float
    y: float
    w: float
    h: float


@dataclass
class Part:
    ref: str
    value: str
    pads: dict = field(default_factory=dict)


@dataclass
class Pcb:
    parts: dict
    segments: list   # (net, x0, y0, x1, y1)
    vias: list       # (net, x, y)


def _net_name(node):
    n = child(node, "net")
    if n is None:
        return None
    return n[-1] if len(n) >= 2 else None


def _prop(fp, name):
    for p in children(fp, "property"):
        if len(p) >= 3 and p[1] == name:
            return p[2]
    return ""


def load(path):
    with open(path, encoding="utf-8") as fh:
        return loads(fh.read())


def loads(text):
    root = parse(text)
    parts, segments, vias = {}, [], []
    for fp in children(root, "footprint"):
        at = child(fp, "at")
        fx, fy = float(at[1]), float(at[2])
        rot = math.radians(float(at[3])) if len(at) > 3 else 0.0
        c, s = math.cos(rot), math.sin(rot)
        ref = _prop(fp, "Reference")
        part = Part(ref, _prop(fp, "Value"))
        for pad in children(fp, "pad"):
            pat = child(pad, "at")
            px, py = float(pat[1]), float(pat[2])
            size = child(pad, "size")
            # KiCad 的旋转角是屏幕上逆时针,y 向下:x' = x + px*cos + py*sin,y' = y - px*sin + py*cos
            part.pads[pad[1]] = Pad(pad[1], _net_name(pad), fx + px * c + py * s, fy - px * s + py * c,
                                    float(size[1]), float(size[2]))
        parts[ref] = part
    for sg in children(root, "segment"):
        a, b = child(sg, "start"), child(sg, "end")
        segments.append((_net_name(sg), float(a[1]), float(a[2]), float(b[1]), float(b[2])))
    for v in children(root, "via"):
        a = child(v, "at")
        vias.append((_net_name(v), float(a[1]), float(a[2])))
    return Pcb(parts, segments, vias)


def resolve_pin(pcb, spec):
    """'REF.PAD' 或 'REF:NET'(取该元件第一个在这个网络上的焊盘)。返回 (ref, pad)。"""
    if ":" in spec:
        ref, net = spec.split(":", 1)
        for num in sorted(pcb.parts[ref].pads, key=lambda s: (len(s), s)):
            if pcb.parts[ref].pads[num].net == net:
                return ref, num
        raise KeyError(f"{ref} 上没有接 {net} 的焊盘")
    ref, num = spec.split(".", 1)
    if ref not in pcb.parts or num not in pcb.parts[ref].pads:
        raise KeyError(f"板子里没有 {spec}")
    return ref, num


def _key(x, y):
    return (round(x * SNAP), round(y * SNAP))


def path_length(pcb, pin_a, pin_b):
    """两个焊盘(必须同网络)之间沿走线的最短长度(mm),和路径上经过的过孔数。
    走线终点和焊盘中心可能差一点(布线格点),焊盘按外接圆半径和同网络的走线端点相连。
    GND 用铺铜,不算;连不通时抛 ValueError。"""
    (ra, na), (rb, nb) = pin_a, pin_b
    pa, pb = pcb.parts[ra].pads[na], pcb.parts[rb].pads[nb]
    if pa.net != pb.net or pa.net is None:
        raise ValueError(f"{ra}.{na}({pa.net}) 和 {rb}.{nb}({pb.net}) 不在同一个网络")
    net = pa.net
    adj = {}

    def edge(u, v, w):
        adj.setdefault(u, []).append((v, w))
        adj.setdefault(v, []).append((u, w))

    pts = {}
    for n, x0, y0, x1, y1 in pcb.segments:
        if n != net:
            continue
        u, v = _key(x0, y0), _key(x1, y1)
        pts[u], pts[v] = (x0, y0), (x1, y1)
        if u != v:
            edge(u, v, math.hypot(x1 - x0, y1 - y0))
    via_keys = {_key(x, y) for n, x, y in pcb.vias if n == net}
    for k in via_keys:   # 孤立的过孔也算节点
        pts.setdefault(k, (k[0] / SNAP, k[1] / SNAP))
    # 同网络的每个焊盘都是节点:走线可以穿过中间的焊盘(如 C3.1)
    for part in pcb.parts.values():
        for p in part.pads.values():
            if p.net != net:
                continue
            pk = ("pad", part.ref, p.num)
            adj.setdefault(pk, [])
            r = math.hypot(p.w, p.h) / 2 + 0.05
            for k, (x, y) in pts.items():
                d = math.hypot(x - p.x, y - p.y)
                if d <= r:
                    edge(pk, k, d)
    if (ra, na) == (rb, nb):
        return 0.0, 0
    dist = {("pad", ra, na): 0.0}
    prev = {}
    heap = [(0.0, ("pad", ra, na))]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist.get(u, math.inf):
            continue
        if u == ("pad", rb, nb):
            break
        for v, w in adj.get(u, []):
            nd = d + w
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(heap, (nd, v))
    if ("pad", rb, nb) not in dist:
        raise ValueError(f"{ra}.{na} 到 {rb}.{nb} 在 {net} 网络里没有走线相连(只有铺铜或没有布通)")
    nvia, u = 0, prev[("pad", rb, nb)]
    while u != ("pad", ra, na):
        if u in via_keys:
            nvia += 1
        u = prev[u]
    return dist[("pad", rb, nb)], nvia
