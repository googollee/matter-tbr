# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
"""由板子(.kicad_pcb)和 params.toml 生成升压电路的 ngspice 网表。

元件和连接取自板子;走线寄生取自两个焊盘之间沿铜走线的长度;人为假设都在 params.toml。
"""
import re

import pcb as pcbmod

_SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6}


def parse_value(s):
    """'1uF 50V' -> 1e-6;'3R' -> 3;'10K' -> 1e4;'68uH 450mA' -> 68e-6(只看第一个词)。"""
    m = re.match(r"\s*([\d.]+)\s*([a-zA-Zµ]?)", s)
    if not m:
        raise ValueError(f"看不懂元件值:{s!r}")
    return float(m.group(1)) * _SI.get(m.group(2), 1.0)


def rated_current(s):
    """值字符串里的额定电流,如 '68uH 450mA' -> 0.45;没写返回 None。"""
    m = re.search(r"([\d.]+)\s*mA", s)
    return float(m.group(1)) * 1e-3 if m else None


def check_coverage(board, params):
    """板子上凡是接在 guard_nets 上的元件,必须在 boost.parts 或 boost.external 里,否则抛 ValueError。
    免得新增的元件被仿真悄悄忽略。"""
    b = params["boost"]
    listed = set(b["parts"]) | set(b["external"])
    guard = set(b["guard_nets"])
    missing = {}
    for ref, part in board.parts.items():
        if ref in listed:
            continue
        nets = sorted({p.net for p in part.pads.values() if p.net in guard})
        if nets:
            missing[ref] = nets
    if missing:
        lines = "; ".join(f"{r}(接 {','.join(ns)})" for r, ns in sorted(missing.items()))
        raise ValueError(f"这些元件接在升压相关网络上,但没列进 params.toml 的 boost.parts 或 boost.external:{lines}")


def trace_parasitics(board, params):
    """每条 [[trace]] 的长度、过孔数、R、L(未乘 l_scale)。"""
    pr = params["parasitics"]
    out = []
    for t in params["trace"]:
        near, far = pcbmod.resolve_pin(board, t["near"]), pcbmod.resolve_pin(board, t["far"])
        length, nvia = pcbmod.path_length(board, near, far)
        out.append(dict(name=t["name"], near=near, far=far, length=length, vias=nvia,
                        r=length * pr["r_per_mm"] + nvia * pr["via_r"],
                        l=length * pr["l_per_mm"] + nvia * pr["via_l"]))
    return out


def _fmt(x):
    return f"{x:.6g}"


def build(board, params, case, traces):
    """返回 (网表文本, 节点名字典)。节点字典给测量和报告用。"""
    ctl, models, lim = params["controller"], params["models"], params["limits"]
    far = {tr["far"] for tr in traces}

    def net_node(net):
        return "0" if net == "GND" else "n_" + re.sub(r"\W", "_", net)

    def node(pin):
        ref, num = pin
        if pin in far:
            return f"f_{ref}_{num}"
        net = board.parts[ref].pads[num].net
        if net is None:
            return f"nc_{ref}_{num}"
        return net_node(net)

    pin = lambda spec: pcbmod.resolve_pin(board, spec)
    v = lambda n: "0" if n == "0" else f"v({n})"   # 地节点在表达式里写 0
    L = [f"* 墨水屏升压电路,情形:{case['name']}(由 board/sim 生成,不要手改)",
         f".model SW {models['mos']}", f".model DSCH {models['diode']}"]
    derate_nets = set(params["boost"]["derate_nets"])
    q = params["boost"]["q"]
    dcfg = params["boost"]["diode"]
    diodes = []
    for ref in params["boost"]["parts"]:
        part = board.parts[ref]
        pads = part.pads
        if ref[0] == "C":
            a, b = node((ref, "1")), node((ref, "2"))
            c = parse_value(part.value)
            if {pads["1"].net, pads["2"].net} & derate_nets:
                c *= case["derate"]
            L.append(f"C{ref} {a} {b} {_fmt(c)}")
        elif ref[0] == "R":
            L.append(f"R{ref} {node((ref, '1'))} {node((ref, '2'))} {_fmt(parse_value(part.value))}")
        elif ref[0] == "L":
            a, b = node((ref, "1")), node((ref, "2"))
            L.append(f"L{ref} {a} m_{ref} {_fmt(parse_value(part.value))}")
            L.append(f"Rdcr{ref} m_{ref} {b} {_fmt(models['l_dcr'])}")
        elif ref[0] == "D":
            an, ca = node((ref, dcfg["anode_pad"])), node((ref, dcfg["cathode_pad"]))
            L.append(f"D{ref} {an} {ca} DSCH")
            diodes.append((ref, an, ca))
        elif ref[0] == "Q":
            nodes = {}
            for role in ("gate", "source", "drain"):
                hit = [n for n, p in pads.items() if p.net == q[role]]
                if len(hit) != 1:
                    raise ValueError(f"{ref} 上接 {q[role]} 的焊盘不是恰好一个:{hit}")
                nodes[role] = node((ref, hit[0]))
            L.append(f"M{ref} {nodes['drain']} {nodes['gate']} {nodes['source']} {nodes['source']} SW W=1 L=1")
            qn = nodes
        else:
            raise ValueError(f"不认识的元件类型:{ref}")
    for i, tr in enumerate(traces):
        near, farn = node(tr["near"]), node(tr["far"])
        L.append(f"Ltr{i} {near} mt{i} {_fmt(tr['l'] * case['l_scale'])}")
        L.append(f"Rtr{i} mt{i} {farn} {_fmt(tr['r'])}")
    # 供电
    L.append(f"Vsup vsrc 0 {case['vin']}")
    L.append(f"Rsup vsrc {node(pin('J1:3V3'))} {params['supply']['rsrc']}")
    # 控制器:时钟 × 使能(PREVGH 低于目标才开)
    f, duty = ctl["f"], ctl["duty"]
    sense, high, low = node(pin(ctl["sense_pin"])), node(pin(ctl["high_pin"])), node(pin(ctl["low_pin"]))
    L.append(f"Vclk clk 0 PULSE(0 1 0 1n 1n {_fmt(duty / f)} {_fmt(1 / f)})")
    L.append(f"Bdrv drvi 0 V={ctl['vgate']}*v(clk)*u({ctl['target']}-v({sense}))")
    L.append(f"Rg drvi {node(pin('J2:GDR'))} {ctl['rg']}")
    # 负载:正压拉出电流,负压灌入电流
    I = case["load_ma"] * 1e-3
    L.append(f"Ihi {high} 0 {_fmt(I)}")
    L.append(f"Ilo 0 {low} {_fmt(I)}")
    L.append(f".ic v({high})=0 v({low})=0")
    tstop, win = params["sim"]["tstop"], params["sim"]["window"]
    t0 = tstop - win
    L.append(f".tran 10n {_fmt(tstop)} 0 10n uic")
    L += [".control", "run"]
    meas = lambda name, kind, expr: L.append(f"meas tran {name} {kind} {expr} from={_fmt(t0)} to={_fmt(tstop)}")
    meas("vh_avg", "avg", f"v({high})")
    meas("vh_pp", "pp", f"v({high})")
    meas("vl_avg", "avg", f"v({low})")
    meas("vl_pp", "pp", f"v({low})")
    L.append(f"let vds={v(qn['drain'])}-{v(qn['source'])}")
    meas("fet_vds", "max", "vds")
    ref_l = next(r for r in params["boost"]["parts"] if r[0] == "L")
    meas("il_pk", "max", f"i(L{ref_l})")
    for ref, an, ca in diodes:
        L.append(f"let vr_{ref}={v(ca)}-{v(an)}")
        meas(f"vr_{ref}", "max", f"vr_{ref}")
    L.append(f"meas tran t_reach when v({high})={_fmt(0.95 * ctl['target'])} rise=1")
    L += ["quit", ".endc", ".end", ""]
    return "\n".join(L), dict(high=high, low=low, diodes=[d[0] for d in diodes], l_ref=ref_l)
