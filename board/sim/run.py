#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
"""读板子(.kicad_pcb)生成升压电路网表,用 ngspice 仿真,按 params.toml 的判据出报告。

用法:run.py [板子.kicad_pcb] [输出目录]
默认 out/board/epaper.kicad_pcb 和 out/board/sim/。判据不通过退出码为 1,没装 ngspice 或仿真出错为 2。
"""
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import netlist  # noqa: E402
import pcb as pcbmod  # noqa: E402

METRICS = ["vh_avg", "vh_pp", "vl_avg", "vl_pp", "fet_vds", "il_pk", "t_reach"]


def load_params(path=None):
    with open(path or HERE / "params.toml", "rb") as fh:
        return tomllib.load(fh)


def run_ngspice(text, workdir, name):
    cir = Path(workdir) / f"{name}.cir"
    cir.write_text(text, encoding="utf-8")
    p = subprocess.run(["ngspice", "-b", str(cir)], capture_output=True, text=True, timeout=900)
    (Path(workdir) / f"{name}.log").write_text(p.stdout + p.stderr, encoding="utf-8")
    return p.stdout


def parse_metrics(out, diodes):
    res = {}
    for k in METRICS + [f"vr_{d}" for d in diodes]:
        m = re.search(rf"^{k}\s*=\s*([-+0-9.eE]+)", out, re.M | re.I)
        res[k] = float(m.group(1)) if m else None
    return res


def evaluate(metrics, params, l_value):
    """返回 [(名称, 实测, 判据说明, 通过)]。测不到的值算不通过。"""
    lim = params["limits"]
    k = lim["derate_factor"]
    rows = []

    def chk(name, val, ok_fn, desc, fmt="{:.2f}", info=False):
        ok = None if info else (val is not None and ok_fn(val))
        rows.append((name, "未测到" if val is None else fmt.format(val), desc, ok))

    chk("PREVGH 平均值 (V)", metrics["vh_avg"], lambda v: v >= lim["prevgh_min"], f"≥ {lim['prevgh_min']}")
    chk("PREVGL 平均值 (V)", metrics["vl_avg"], lambda v: v <= lim["prevgl_max"], f"≤ {lim['prevgl_max']}")
    # 屏的手册没有给纹波要求,只出数,不判定
    chk("PREVGH 引脚纹波 (Vpp)", metrics["vh_pp"], None, "手册没有要求", info=True)
    chk("PREVGL 引脚纹波 (Vpp)", metrics["vl_pp"], None, "手册没有要求", info=True)
    # 上电时间主要由假设的控制器(占空比、频率)决定,不是板子的性质,只供参考
    t = None if metrics["t_reach"] is None else metrics["t_reach"] * 1e3
    chk("PREVGH 达到 95% 目标的时间 (ms)", t, None, "取决于假设的控制器", info=True)
    dmax = lim["diode_vr_rated"] * k
    for key in sorted(m for m in metrics if m.startswith("vr_")):
        chk(f"{key[3:]} 反向电压 (V)", metrics[key], lambda v: v <= dmax, f"≤ {dmax:.1f}({lim['diode_vr_rated']:g} V × {k:g})")
    fmax = lim["fet_vds_rated"] * k
    chk("Q1 漏源电压 (V)", metrics["fet_vds"], lambda v: v <= fmax, f"≤ {fmax:.1f}({lim['fet_vds_rated']:g} V × {k:g})")
    if l_value is not None:
        imax = l_value * lim["inductor_ipk_factor"]
        chk("L1 峰值电流 (A)", metrics["il_pk"], lambda v: v <= imax, f"≤ {imax:.2f}(额定 × {lim['inductor_ipk_factor']:g})", "{:.3f}")
    return rows


def report(board_path, traces, results, params):
    L = ["# 升压电路仿真报告", "",
         f"板子:`{board_path}`。电路和走线长度取自这个文件,假设和判据见 `board/sim/params.toml`。", "",
         "## 走线寄生(沿铜走线的最短长度)", "",
         "| 走线 | 近端 | 远端 | 长度 (mm) | 过孔 | R (mΩ) | L (nH) |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for t in traces:
        L.append(f"| {t['name']} | {t['near'][0]}.{t['near'][1]} | {t['far'][0]}.{t['far'][1]} | {t['length']:.1f} | {t['vias']} "
                 f"| {t['r'] * 1e3:.0f} | {t['l'] * 1e9:.1f} |")
    ctl = params["controller"]
    L += ["", "## 假设", "",
          f"- 控制器是行为模型:{ctl['f'] / 1e3:g} kHz、占空比 {ctl['duty']:g}、PREVGH 高于 {ctl['target']:g} V 就停。真实控制器在 SSD1681 内部,这里只是近似。",
          "- 二极管、MOSFET 模型是手写的近似值,不是厂商模型。",
          "- 地按理想地平面处理,不计地线上的寄生。", ""]
    allok = True
    for r in results:
        c = r["case"]
        L += [f"## 情形:{c['name']}" + ("" if c["gate"] else "(仅供参考,不参与判定)"), "",
              f"负载 {c['load_ma']:g} mA,走线电感 ×{c['l_scale']:g},电容容量 ×{c['derate']:g},输入 {c['vin']:g} V。", "",
              "| 项目 | 实测 | 判据 | 结果 |", "| --- | --- | --- | --- |"]
        for name, val, desc, ok in r["rows"]:
            L.append(f"| {name} | {val} | {desc} | {'仅供参考' if ok is None else '通过' if ok else '不通过'} |")
            if c["gate"] and ok is False:
                allok = False
        L.append("")
    L += ["## 结论", "", "全部判定情形通过。" if allok else "有判据不通过,见上表。", ""]
    return "\n".join(L), allok


def main(argv):
    board_path = Path(argv[1]) if len(argv) > 1 else HERE.parents[1] / "out/board/epaper.kicad_pcb"
    outdir = Path(argv[2]) if len(argv) > 2 else HERE.parents[1] / "out/board/sim"
    if shutil.which("ngspice") is None:
        print("需要 ngspice:macOS 用 `brew install ngspice`,Linux 用 `apt install ngspice`", file=sys.stderr)
        return 2
    if not board_path.exists():
        print(f"没有 {board_path},先运行 make board", file=sys.stderr)
        return 2
    outdir.mkdir(parents=True, exist_ok=True)
    params = load_params()
    board = pcbmod.load(board_path)
    try:
        netlist.check_coverage(board, params)
        traces = netlist.trace_parasitics(board, params)
    except (ValueError, KeyError) as e:
        print(f"板子和 params.toml 对不上:{e}", file=sys.stderr)
        return 2
    l_ref = next(r for r in params["boost"]["parts"] if r[0] == "L")
    l_rated = netlist.rated_current(board.parts[l_ref].value)
    results = []
    for c in params["case"]:
        text, info = netlist.build(board, params, c, traces)
        out = run_ngspice(text, outdir, "boost-" + c["id"])
        m = parse_metrics(out, info["diodes"])
        if all(v is None for v in m.values()):
            print(f"情形 {c['name']} 仿真没有输出,见 {outdir}/*.log", file=sys.stderr)
            return 2
        results.append(dict(case=c, metrics=m, rows=evaluate(m, params, l_rated)))
    text, ok = report(board_path, traces, results, params)
    (outdir / "report.md").write_text(text, encoding="utf-8")
    (outdir / "result.json").write_text(json.dumps(
        [dict(case=r["case"], metrics=r["metrics"], checks=[dict(name=n, value=v, limit=d, ok=o) for n, v, d, o in r["rows"]]) for r in results],
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(text)
    print(f"报告:{outdir / 'report.md'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
