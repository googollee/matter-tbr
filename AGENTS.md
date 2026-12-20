# AGENTS.md

本项目的文档放在 `docs/` 目录。文档规则见 `docs/README.md`，操作文档前先读。三类文档或根目录 `README.md` 实质修改后，或安装、运行方式和常用命令变化后，使用 `doc-reviewer` subagent 按 `docs/review.md` 审查 `docs/check.py` 查不了的内容，再根据结果修改，拿不准的先询问用户；无法使用该 subagent 时，自行对照 `docs/review.md` 审查。

## 代码与设计

发现代码与设计冲突时，先询问用户，不要擅自修改任何一方。例外情况见 `docs/README.md` 的「变更顺序」。

## 验证

修改后运行对应的检查，全部通过才算完成。不要为了通过检查而修改或跳过测试、放宽检查规则；需要修改时，先询问用户。

- 文档：`python3 docs/check.py`
- 文档校验脚本：`python3 docs/test_check.py`（修改 `docs/check.py` 时）
- 代码：`make fw-test`（与 CI 一致）
- 墨水屏插板（`board/` 下的改动）：`make board-sim`（需要 kicad-cli 和 ngspice，不在 CI 里）

检查命令未填写时，告诉用户缺少这一项检查，不要自行猜测命令。
