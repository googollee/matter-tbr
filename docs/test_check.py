#!/usr/bin/env python3
"""check.py 的测试。

用法：python3 docs/test_check.py
每个测试在临时 git 仓库中生成一套合规文档，再按需改出违规内容。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True  # 不在 docs/ 中生成 __pycache__

import check  # noqa: E402

SOURCE = Path(__file__).resolve().parent

PRD = """---
type: prd
review: review.md#prd
---

# 示例 PRD

## 背景与目标

目标。

## 用户

用户。

## 场景

场景。

## 需求

### F-001

**离线使用**

描述：断网时可用。

验收：断网后能打开。

## 非目标

无。
"""

DESIGN = """---
type: design
review: review.md#design
---

# 示例设计

## 概述

见 [F-001](prd.md#f-001)。

## 组成与职责

一个模块。

## 协作方式

无。

## 关键接口

无。

## 相关决策

- [0001 存储](adr/0001-storage.md)
"""

ADR = """---
type: adr
status: 生效
review: ../review.md#adr
---

# 0001 存储

## 决策

用文件。

## 细节

目录为 `data/`。

## 依据

[F-001](../prd.md#f-001)

## 备选方案

### 数据库（未采纳）

过重。

## 影响

无。
"""


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.root = self.repo / "docs"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        for rel in ["check.py", "README.md", "review.md", check.README_TEMPLATE, *check.TEMPLATES]:
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(SOURCE / rel, self.root / rel)
        self.write("docs/prd.md", PRD)
        self.write("docs/design.md", DESIGN)
        self.write("docs/adr/0001-storage.md", ADR)
        self.write("README.md", "# 示例\n\n[设计](docs/design.md)\n")

    def write(self, rel: str, text: str) -> Path:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def replace(self, rel: str, old: str, new: str) -> None:
        text = (self.repo / rel).read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.write(rel, text.replace(old, new))

    def diags(self) -> list[tuple[str, str, str]]:
        found = check.run_checks(check.build_index(self.root))
        # check.py 自身按导入路径排除，临时目录中的副本需在此忽略
        return [
            (d.path.relative_to(self.repo).as_posix(), d.level, d.msg)
            for d in found
            if d.path != self.root / "check.py"
        ]

    def assertDiag(self, rel: str, level: str, text: str) -> None:
        found = self.diags()
        self.assertTrue(
            any(p == rel and lv == level and text in msg for p, lv, msg in found),
            f"缺少 {rel} {level} {text!r}，实际：{found}",
        )


class DocTests(Case):
    def test_clean(self) -> None:
        self.assertEqual(self.diags(), [])

    def test_missing_section(self) -> None:
        self.replace("docs/adr/0001-storage.md", "## 影响", "## 其他")
        self.assertDiag("docs/adr/0001-storage.md", "error", "缺少章节「影响」")

    def test_bad_status(self) -> None:
        self.replace("docs/adr/0001-storage.md", "status: 生效", "status: 完成")
        self.assertDiag("docs/adr/0001-storage.md", "error", "status")

    def test_alternative_not_marked(self) -> None:
        self.replace("docs/adr/0001-storage.md", "数据库（未采纳）", "数据库")
        self.assertDiag("docs/adr/0001-storage.md", "error", "（未采纳）")

    def test_duplicate_adr_number(self) -> None:
        self.write("docs/adr/0001-other.md", ADR)
        self.assertDiag("docs/adr/0001-other.md", "error", "编号 0001 重复")

    def test_missing_requirement_anchor(self) -> None:
        self.replace("docs/design.md", "prd.md#f-001", "prd.md#f-009")
        self.assertDiag("docs/design.md", "error", "#f-009")

    def test_adr_must_not_link_design(self) -> None:
        self.replace("docs/adr/0001-storage.md", "用文件。", "见 [设计](../design.md)。")
        self.assertDiag("docs/adr/0001-storage.md", "error", "不允许的引用")

    def test_unreferenced_other_document(self) -> None:
        self.write("docs/guide.md", "# 指南\n")
        self.assertDiag("docs/guide.md", "warning", "未被设计或 ADR 引用")


class LocationTests(Case):
    def test_document_outside_docs(self) -> None:
        for rel in ["src/NOTES.md", "guide.rst", "src/README.md"]:
            self.write(rel, "t\n")
        for rel in ["src/NOTES.md", "guide.rst", "src/README.md"]:
            self.assertDiag(rel, "warning", "docs/ 之外")

    def test_exceptions(self) -> None:
        for rel in [
            *check.TOP_LEVEL_DOCS,
            ".github/PR.md",
            "third_party/x/README.md",
            "lib/vendor/y/a.rst",
            "src/main.py",
        ]:
            self.write(rel, "t\n")
        self.assertEqual(self.diags(), [])

    def test_ignored_file(self) -> None:
        self.write(".gitignore", "build/\n")
        self.write("build/out.md", "t\n")
        self.assertEqual(self.diags(), [])


class ReadmeTests(Case):
    def test_missing_in_project(self) -> None:
        (self.repo / "README.md").unlink()
        self.assertDiag("README.md", "warning", "缺少 README.md")

    def test_missing_in_template(self) -> None:
        (self.repo / "README.md").unlink()
        (self.root / "prd.md").unlink()
        self.assertFalse(any(p == "README.md" for p, _, _ in self.diags()))

    def test_broken_link(self) -> None:
        self.write("README.md", "[设计](docs/none.md) [外部](https://example.com) [节](#a)\n")
        self.assertEqual(
            [d for d in self.diags() if d[0] == "README.md"],
            [("README.md", "error", "链接目标不存在：docs/none.md")],
        )

    def test_link_outside_repo(self) -> None:
        self.write("README.md", "[上级](../x.md)\n")
        self.assertDiag("README.md", "error", "仓库之外")

    def test_unfilled_template(self) -> None:
        shutil.copy(self.root / check.README_TEMPLATE, self.repo / "README.md")
        self.assertDiag("README.md", "error", "残留模板占位")
        self.assertDiag("README.md", "warning", "HTML 注释")


class HookTests(Case):
    def hook(self, path: Path) -> subprocess.CompletedProcess[str]:
        # 运行临时仓库中的 check.py，使脚本自身按路径排除
        return subprocess.run(
            [sys.executable, "-B", str(self.root / "check.py"), "--hook"],
            input=json.dumps({"tool_input": {"file_path": str(path)}}),
            capture_output=True,
            text=True,
        )

    def context(self, result: subprocess.CompletedProcess[str]) -> str:
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PostToolUse")
        return output["additionalContext"]

    def assertSilent(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_clean(self) -> None:
        self.assertSilent(self.hook(self.root / "prd.md"))

    def test_warning_only(self) -> None:
        path = self.write("docs/guide.md", "# 指南\n")
        self.assertIn("未被设计或 ADR 引用", self.context(self.hook(path)))

    def test_error_blocks(self) -> None:
        self.replace("docs/prd.md", "## 非目标", "## 其他")
        result = self.hook(self.root / "prd.md")
        self.assertEqual(result.returncode, 2)
        self.assertIn("缺少章节「非目标」", result.stderr)

    def test_document_outside_docs(self) -> None:
        path = self.write("src/NOTES.md", "t\n")
        self.assertIn("docs/ 之外", self.context(self.hook(path)))

    def test_code_outside_docs_skipped(self) -> None:
        self.write("src/NOTES.md", "t\n")
        self.assertSilent(self.hook(self.write("src/main.py", "")))


if __name__ == "__main__":
    unittest.main()
