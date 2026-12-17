# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
"""board/sim 的单元测试:解析、走线路径长度、网表生成、判据。不需要 ngspice,也不需要真的板子文件。"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import netlist  # noqa: E402
import pcb  # noqa: E402
import run  # noqa: E402
import sexpr  # noqa: E402


def fp(ref, value, at, pads):
    """生成一个封装的 .kicad_pcb 文本。pads: [(号, 网络, x, y)];网络为 None 表示没接。"""
    ps = ""
    for num, net, x, y in pads:
        n = f'(net "{net}")' if net else ""
        ps += f'(pad "{num}" smd rect (at {x} {y}) (size 1 1) (layers "F.Cu") {n})'
    return (f'(footprint "X" (layer "F.Cu") (at {at}) (property "Reference" "{ref}" (at 0 0 0)) '
            f'(property "Value" "{value}" (at 0 0 0)) {ps})')


def seg(net, x0, y0, x1, y1):
    return f'(segment (start {x0} {y0}) (end {x1} {y1}) (width 0.25) (layer "F.Cu") (net "{net}"))'


def via(net, x, y):
    return f'(via (at {x} {y}) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net "{net}"))'


def board(*items):
    return pcb.loads("(kicad_pcb (version 1) " + " ".join(items) + ")")


class SexprTest(unittest.TestCase):
    def test_nested_and_quotes(self):
        t = sexpr.parse('(a "b c" (d 1 2) (e "x\\"y"))')
        self.assertEqual(t, ["a", "b c", ["d", "1", "2"], ["e", 'x"y']])

    def test_unbalanced(self):
        for bad in ["(a (b)", "(a))", "", '(a "b)']:
            with self.assertRaises(ValueError):
                sexpr.parse(bad)


class PcbTest(unittest.TestCase):
    def test_pad_rotation_follows_kicad(self):
        # 封装旋转 +90°(屏幕上逆时针),焊盘在封装 +x 方向 1 mm,转后应在封装中心上方(y 变小)
        b = board(fp("U1", "v", "10 10 90", [("1", "A", 1, 0)]))
        p = b.parts["U1"].pads["1"]
        self.assertAlmostEqual(p.x, 10.0)
        self.assertAlmostEqual(p.y, 9.0)

    def test_value_and_net(self):
        b = board(fp("C1", "1uF 50V", "0 0", [("1", "N", 0, 0), ("2", None, 1, 0)]))
        self.assertEqual(b.parts["C1"].value, "1uF 50V")
        self.assertEqual(b.parts["C1"].pads["1"].net, "N")
        self.assertIsNone(b.parts["C1"].pads["2"].net)

    def test_resolve_pin(self):
        b = board(fp("J1", "v", "0 0", [("1", "GND", 0, 0), ("2", "3V3", 1, 0), ("3", "3V3", 2, 0)]))
        self.assertEqual(pcb.resolve_pin(b, "J1:3V3"), ("J1", "2"))
        self.assertEqual(pcb.resolve_pin(b, "J1.3"), ("J1", "3"))
        with self.assertRaises(KeyError):
            pcb.resolve_pin(b, "J1:NOPE")


class PathTest(unittest.TestCase):
    def setUp(self):
        # A(0,0) -- 走线 -- B(4,0,中间焊盘) -- 走线(含过孔) -- C(4,3)
        self.b = board(
            fp("A", "v", "0 0", [("1", "N", 0, 0)]),
            fp("B", "v", "4 0", [("1", "N", 0, 0)]),
            fp("C", "v", "4 3", [("1", "N", 0, 0)]),
            fp("D", "v", "9 9", [("1", "N", 0, 0)]),   # 同网络但没连上
            fp("E", "v", "0 5", [("1", "M", 0, 0)]),
            seg("N", 0, 0, 3.8, 0), seg("N", 4.1, 0.1, 4.1, 1.5), via("N", 4.1, 1.5), seg("N", 4.1, 1.5, 4, 3),
        )

    def test_through_intermediate_pad_counts_vias(self):
        length, nvia = pcb.path_length(self.b, ("A", "1"), ("C", "1"))
        # 0->3.8,到 B 焊盘中心 0.2;B 中心到 (4.1,0.1) 0.14;再 1.4 + 1.5 到 (4,3) 附近
        self.assertGreater(length, 7.0)
        self.assertLess(length, 7.6)
        self.assertEqual(nvia, 1)

    def test_same_pad(self):
        self.assertEqual(pcb.path_length(self.b, ("A", "1"), ("A", "1")), (0.0, 0))

    def test_disconnected_raises(self):
        with self.assertRaises(ValueError):
            pcb.path_length(self.b, ("A", "1"), ("D", "1"))

    def test_different_net_raises(self):
        with self.assertRaises(ValueError):
            pcb.path_length(self.b, ("A", "1"), ("E", "1"))


class ValueTest(unittest.TestCase):
    def test_parse_value(self):
        for s, v in [("1uF 50V", 1e-6), ("4.7uF 50V", 4.7e-6), ("100nF 50V", 1e-7), ("68uH 450mA", 68e-6),
                     ("3R", 3.0), ("10K", 1e4), ("MBR0530", None)]:
            if v is None:
                with self.assertRaises(ValueError):
                    netlist.parse_value(s)
            else:
                self.assertAlmostEqual(netlist.parse_value(s) / v, 1.0)

    def test_rated_current(self):
        self.assertAlmostEqual(netlist.rated_current("68uH 450mA"), 0.45)
        self.assertIsNone(netlist.rated_current("1uF 50V"))


def small_params():
    return {
        "boost": {"parts": ["L1", "Q1", "D2", "C5"], "derate_nets": ["PREVGH"],
                  "q": {"ref": "Q1", "gate": "GDR", "source": "RESE", "drain": "N"},
                  "diode": {"cathode_pad": "1", "anode_pad": "2"}},
        "trace": [],
        "controller": {"f": 1e5, "duty": 0.4, "vgate": 3.3, "rg": 20.0, "target": 22.0,
                       "sense_pin": "C5.1", "high_pin": "C5.1", "low_pin": "C5.1"},
        "supply": {"vin": 3.3, "rsrc": 0.05},
        "models": {"mos": "NMOS (LEVEL=1)", "diode": "D (IS=1e-6)", "l_dcr": 0.9},
        "sim": {"tstop": 1e-3, "window": 2e-4},
        "limits": {},
    }


class NetlistTest(unittest.TestCase):
    def setUp(self):
        self.b = board(
            fp("J1", "v", "0 0", [("1", "3V3", 0, 0)]),
            fp("J2", "v", "0 0", [("1", "GDR", 0, 0)]),
            fp("L1", "68uH 450mA", "0 0", [("1", "3V3", 0, 0), ("2", "N", 1, 0)]),
            fp("Q1", "v", "0 0", [("1", "GDR", 0, 0), ("2", "RESE", 1, 0), ("3", "N", 2, 0)]),
            fp("D2", "v", "0 0", [("1", "GND", 0, 0), ("2", "N", 1, 0)]),
            fp("C5", "1uF 50V", "0 0", [("1", "PREVGH", 0, 0), ("2", "GND", 1, 0)]),
        )
        self.case = {"name": "t", "load_ma": 1.0, "l_scale": 2.0, "derate": 0.5, "vin": 3.3, "gate": True}

    def build(self, traces=()):
        return netlist.build(self.b, small_params(), self.case, list(traces))

    def test_elements_and_derate(self):
        text, info = self.build()
        self.assertIn("CC5 n_PREVGH 0 5e-07", text)          # 1 µF × 降额 0.5,接 PREVGH 的才降额
        self.assertIn("LL1 n_3V3 m_L1 6.8e-05", text)
        self.assertIn("DD2 n_N 0 DSCH", text)                # 阳极 2 脚接 N,阴极 1 脚接地
        self.assertIn("MQ1 n_N n_GDR n_RESE n_RESE SW", text)
        self.assertIn("let vr_D2=0-v(n_N)", text)            # 地节点不写成 v(0)
        self.assertIn("Ihi n_PREVGH 0 0.001", text)

    def test_trace_isolates_far_pin_and_scales_l(self):
        tr = dict(name="N", near=("L1", "2"), far=("Q1", "3"), length=10.0, vias=0, r=0.02, l=8e-9)
        text, _ = self.build([tr])
        self.assertIn("MQ1 f_Q1_3 n_GDR", text)              # 漏极变成远端节点
        self.assertIn("Ltr0 n_N mt0 1.6e-08", text)          # 8 nH × l_scale 2
        self.assertIn("Rtr0 mt0 f_Q1_3 0.02", text)

    def test_q_needs_exactly_one_pad_per_role(self):
        self.b.parts["Q1"].pads["2"].net = "GDR"
        with self.assertRaises(ValueError):
            self.build()


class CoverageTest(unittest.TestCase):
    PARAMS = {"boost": {"parts": ["L1"], "external": ["J1"], "guard_nets": ["N", "3V3"]}}

    def test_listed_and_external_ok(self):
        b = board(fp("L1", "v", "0 0", [("1", "3V3", 0, 0)]), fp("J1", "v", "0 0", [("1", "3V3", 0, 0)]),
                  fp("C9", "v", "0 0", [("1", "OTHER", 0, 0)]))   # 不在 guard 网络上的元件不管
        netlist.check_coverage(b, self.PARAMS)

    def test_unlisted_part_on_guarded_net_raises(self):
        b = board(fp("L1", "v", "0 0", [("1", "3V3", 0, 0)]), fp("C8", "1uF", "0 0", [("1", "N", 0, 0)]))
        with self.assertRaises(ValueError) as cm:
            netlist.check_coverage(b, self.PARAMS)
        self.assertIn("C8", str(cm.exception))


class EvaluateTest(unittest.TestCase):
    PARAMS = {"limits": {"prevgh_min": 20.0, "prevgl_max": -20.0, "diode_vr_rated": 30.0,
                         "fet_vds_rated": 30.0, "derate_factor": 0.8, "inductor_ipk_factor": 1.0}}
    GOOD = {"vh_avg": 22.0, "vh_pp": 0.5, "vl_avg": -21.0, "vl_pp": 0.5, "fet_vds": 23.0, "il_pk": 0.2,
            "t_reach": 5e-3, "vr_D1": 22.0}

    def rows(self, **over):
        return {r[0]: r for r in run.evaluate({**self.GOOD, **over}, self.PARAMS, 0.45)}

    def test_all_pass(self):
        rows = self.rows()
        self.assertFalse([n for n, r in rows.items() if r[3] is False])

    def test_diode_over_derated_limit_fails(self):
        self.assertFalse(self.rows(vr_D1=25.0)["D1 反向电压 (V)"][3])   # 30 × 0.8 = 24

    def test_unmeasured_fails(self):
        self.assertFalse(self.rows(vh_avg=None)["PREVGH 平均值 (V)"][3])

    def test_startup_time_is_informational(self):
        self.assertIsNone(self.rows(t_reach=1.0)["PREVGH 达到 95% 目标的时间 (ms)"][3])

    def test_ripple_is_informational(self):
        rows = self.rows(vh_pp=50.0, vl_pp=50.0)
        self.assertIsNone(rows["PREVGH 引脚纹波 (Vpp)"][3])
        self.assertIsNone(rows["PREVGL 引脚纹波 (Vpp)"][3])

    def test_inductor_current_limit(self):
        self.assertFalse(self.rows(il_pk=0.5)["L1 峰值电流 (A)"][3])


if __name__ == "__main__":
    unittest.main()
