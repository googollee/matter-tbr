#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
#
# 生成墨水屏插板的 KiCad 工程、DRC 报告、嘉立创下单文件,输出到 out/epaper/。
# 需要 kicad-cli(KiCad 9 及以上)和项目的 .venv(numpy)。
# 第一次(或改了布局/布线代码后)自动布线要 5-10 分钟,结果缓存在 out/epaper/route.cache。
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=out/epaper
PY=${PY:-.venv/bin/python}

mkdir -p "$OUT"
"$PY" board/gen_board.py "$OUT"

# 填充铺铜并检查;DRC 有 error 就停
kicad-cli pcb drc --refill-zones --save-board --severity-error --format report \
  --output "$OUT/drc-errors.rpt" "$OUT/epaper.kicad_pcb"
if grep -q '^\[' "$OUT/drc-errors.rpt"; then
  echo "DRC 有错误,见 $OUT/drc-errors.rpt" >&2
  exit 1
fi
kicad-cli pcb drc --severity-all --format report --output "$OUT/drc.rpt" "$OUT/epaper.kicad_pcb" >/dev/null

rm -rf "$OUT/gerber" "$OUT/jlc"
mkdir -p "$OUT/gerber" "$OUT/jlc"
kicad-cli pcb export gerbers --layers "F.Cu,B.Cu,F.Paste,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts" \
  --use-drill-file-origin --subtract-soldermask --output "$OUT/gerber/" "$OUT/epaper.kicad_pcb" >/dev/null
kicad-cli pcb export drill --format excellon --drill-origin plot --excellon-units mm \
  --excellon-separate-th --output "$OUT/gerber/" "$OUT/epaper.kicad_pcb" >/dev/null
(cd "$OUT/gerber" && zip -q -j ../jlc/epaper-gerber.zip ./*)
cp "$OUT/bom.csv" "$OUT/cpl.csv" "$OUT/jlc/"
kicad-cli pcb render --side top --output "$OUT/top.png" --width 1400 --height 1100 "$OUT/epaper.kicad_pcb" >/dev/null
kicad-cli pcb render --side bottom --output "$OUT/bottom.png" --width 1400 --height 1100 "$OUT/epaper.kicad_pcb" >/dev/null
echo "完成:$OUT/jlc/(epaper-gerber.zip、bom.csv、cpl.csv)"
