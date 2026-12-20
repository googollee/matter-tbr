#!/usr/bin/env python3
"""docs/ 文档校验脚本。

执行 README.md 中可以机械检查的规则，规则以 README.md 为准。
review.md 中需要理解语义的检查项（越界内容、复述等）不在本脚本范围内。

用法：python3 docs/check.py [--hook] [文档根目录]
默认检查本文件所在目录。输出格式为 `路径:行号: 级别: 说明`，有 error 时退出码为 1。
--hook：作为 Claude Code PostToolUse hook 运行，见 hook_main。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import unquote


# ---------------------------------------------------------------------------
# 规则常量：与 README.md、review.md、各模板对照
# ---------------------------------------------------------------------------


class Kind(Enum):
    PRD = "prd"
    DESIGN = "design"
    DESIGN_MODULE = "design-module"
    ADR = "adr"
    ADR_DEPRECATED = "adr-deprecated"
    RULE = "rule"  # README.md、review.md
    OTHER = "other"


KIND_NAME = {
    Kind.PRD: "PRD",
    Kind.DESIGN: "设计",
    Kind.DESIGN_MODULE: "模块设计",
    Kind.ADR: "ADR",
    Kind.ADR_DEPRECATED: "废弃 ADR",
    Kind.RULE: "规则文件",
    Kind.OTHER: "其他文档",
}

# 三类文档（废弃 ADR 除外）：受完整检查的类型
CHECKED_KINDS = {Kind.PRD, Kind.DESIGN, Kind.DESIGN_MODULE, Kind.ADR}

TEMPLATES = {
    "prd.template.md": Kind.PRD,
    "design.template.md": Kind.DESIGN,
    "adr/0000-template.md": Kind.ADR,
}
RULE_FILES = {"README.md", "review.md"}
README_TEMPLATE = "readme.template.md"  # 项目根目录 README.md 的模板

# README.md「文档位置」：docs/ 之外的文档及例外
DOC_SUFFIXES = {".md", ".markdown", ".rst", ".adoc", ".org"}
TOP_LEVEL_DOCS = {"README.md", "LICENSE.md", "AGENTS.md", "CLAUDE.md"}
UPSTREAM_DIRS = {"third_party", "vendor"}

FRONTMATTER_KEYS = {
    Kind.PRD: {"type", "review"},
    Kind.DESIGN: {"type", "review"},
    Kind.DESIGN_MODULE: {"type", "review"},
    Kind.ADR: {"type", "status", "review"},
}
FRONTMATTER_TYPE = {
    Kind.PRD: "prd",
    Kind.DESIGN: "design",
    Kind.DESIGN_MODULE: "design",
    Kind.ADR: "adr",
}
REVIEW_VALUE = {
    Kind.PRD: "review.md#prd",
    Kind.DESIGN: "review.md#design",
    Kind.DESIGN_MODULE: "review.md#design",
    Kind.ADR: "../review.md#adr",
}

_DESIGN_SECTIONS = ["概述", "组成与职责", "协作方式", "关键接口", "相关决策"]  # 「数据」可选
REQUIRED_SECTIONS = {
    Kind.PRD: ["背景与目标", "用户", "场景", "需求", "非目标"],
    Kind.ADR: ["决策", "依据", "备选方案", "影响"],
    Kind.DESIGN: _DESIGN_SECTIONS,
    Kind.DESIGN_MODULE: _DESIGN_SECTIONS,
}

# 源类型 -> 允许链接的目标类型（README.md「引用规则」）
ALLOWED_LINKS = {
    Kind.PRD: set(),
    Kind.ADR: {Kind.PRD, Kind.OTHER},
    Kind.DESIGN: {Kind.PRD, Kind.ADR, Kind.DESIGN_MODULE, Kind.OTHER},
    Kind.DESIGN_MODULE: {Kind.PRD, Kind.ADR, Kind.OTHER},
}
# 允许外部 URL 的类型；外部 URL 视为其他文档
EXTERNAL_ALLOWED = {Kind.ADR, Kind.DESIGN, Kind.DESIGN_MODULE}

STATUS_WORDS = ("提议", "生效", "废弃")

# 模板残留
RESIDUE_LINES = {"**需求名称**", "# 项目名称 PRD"}

ADR_FILE_RE = re.compile(r"^(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
ADR_NUM_RE = re.compile(r"^(\d{4})-")
ADR_TITLE_RE = re.compile(r"^(\d{4})\s+\S")
REQ_ID_RE = re.compile(r"^F-\d{3}$")
REQ_NAME_RE = re.compile(r"^\*\*[^*]+\*\*$")
DEPRECATED_RE = re.compile(r"^废弃（.+）$")
SUPERSEDE_RE = re.compile(r"被([^）]*)取代")

FM_LINE_RE = re.compile(r"^([A-Za-z_][\w-]*):(?:\s+(.*))?$")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
INLINE_LINK_RE = re.compile(r"!?\[([^\[\]]*)\]\(([^()\s]*)(?:\s+\"[^\"]*\")?\)")
REF_DEF_RE = re.compile(r"^ {0,3}\[[^\]]+\]:")
REF_USE_RE = re.compile(r"\[[^\[\]]+\]\[[^\[\]]*\]")
BARE_URL_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://|<[a-zA-Z][a-zA-Z0-9+.-]*:[^>\s]*>")
BARE_REQ_RE = re.compile(r"(?<![\w-])F-\d{3}(?![\w-])")
BARE_ADR_RE = re.compile(r"ADR\s*-?\s*\d{4}")
BARE_PATH_RE = re.compile(r"[\w./-]*\w\.md(?![\w-])")
SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
PLACEHOLDER_RE = re.compile(r"<[^<>\n]*[一-鿿][^<>\n]*>")
NNNN_RE = re.compile(r"\bNNNN\b")


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------


@dataclass
class Diag:
    path: Path
    line: int
    level: str  # "error" | "warning"
    msg: str


@dataclass
class Link:
    raw: str
    path: str
    anchor: Optional[str]
    line: int


@dataclass
class Heading:
    level: int
    text: str
    line: int


@dataclass
class Doc:
    path: Path  # 绝对路径
    rel: str  # 相对文档根目录，POSIX 形式
    kind: Kind
    template: bool
    lines: list[str] = field(default_factory=list)
    # 与 lines 等长；frontmatter、代码、HTML 注释已替换为空白
    masked: list[str] = field(default_factory=list)
    frontmatter: Optional[dict[str, tuple[str, int]]] = None
    headings: list[Heading] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    comment_lines: list[int] = field(default_factory=list)
    diags: list[Diag] = field(default_factory=list)  # 解析阶段发现的问题

    def error(self, line: int, msg: str) -> Diag:
        return Diag(self.path, line, "error", msg)


@dataclass
class Index:
    root: Path
    docs: dict[Path, Doc]  # 解析过的 Markdown（三类文档、模板、规则文件）
    others: list[Path]  # 其他文档
    adr_numbers: dict[str, list[Doc]]
    prd_anchors: set[str]
    review_anchors: set[str]


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------


def classify(rel: str) -> tuple[Kind, bool]:
    """按相对路径判断文档类型，返回 (类型, 是否模板)。"""
    if rel in TEMPLATES:
        return TEMPLATES[rel], True
    if rel in RULE_FILES:
        return Kind.RULE, False
    if rel == "prd.md":
        return Kind.PRD, False
    if rel == "design.md":
        return Kind.DESIGN, False
    if re.fullmatch(r"design-[^/]+\.md", rel):
        return Kind.DESIGN_MODULE, False
    parts = rel.split("/")
    if rel.endswith(".md"):
        if len(parts) == 3 and parts[:2] == ["adr", "deprecated"]:
            return Kind.ADR_DEPRECATED, False
        if len(parts) == 2 and parts[0] == "adr":
            return Kind.ADR, False
    return Kind.OTHER, False


def split_frontmatter(doc: Doc) -> int:
    """解析 frontmatter，返回正文起始行下标（0 起）。"""
    lines = doc.lines
    if not lines or lines[0].strip() != "---":
        return 0
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        doc.diags.append(doc.error(1, "frontmatter 没有闭合的 ---"))
        return 0
    fm: dict[str, tuple[str, int]] = {}
    for i in range(1, end):
        line = lines[i]
        if not line.strip():
            continue
        m = FM_LINE_RE.match(line)
        if not m:
            doc.diags.append(doc.error(i + 1, "frontmatter 只允许扁平的 key: value"))
            continue
        key, value = m.group(1), (m.group(2) or "").strip()
        if key in fm:
            doc.diags.append(doc.error(i + 1, f"frontmatter 字段 {key} 重复"))
        fm[key] = (value, i + 1)
    doc.frontmatter = fm
    return end + 1


def mask_body(doc: Doc, start: int) -> None:
    """把围栏代码块、行内代码、HTML 注释替换为空白，保留行号和列号。"""
    lines = doc.lines
    out = [""] * len(lines)
    fence: Optional[tuple[str, int]] = None
    in_comment = False
    for i in range(start, len(lines)):
        line = lines[i]
        if fence:
            m = re.match(r"^ {0,3}(`{3,}|~{3,})\s*$", line)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]:
                fence = None
            continue
        if not in_comment:
            m = FENCE_RE.match(line)
            if m:
                fence = (m.group(1)[0], len(m.group(1)))
                continue
        buf: list[str] = []
        j, n = 0, len(line)
        while j < n:
            if in_comment:
                k = line.find("-->", j)
                end = n if k < 0 else k + 3
                buf.append(" " * (end - j))
                j = end
                in_comment = k < 0
            elif line.startswith("<!--", j):
                doc.comment_lines.append(i + 1)
                in_comment = True
                buf.append(" " * 4)
                j += 4
            elif line[j] == "`":
                k = j
                while k < n and line[k] == "`":
                    k += 1
                run = line[j:k]
                m = re.compile(r"(?<!`)" + run + r"(?!`)").search(line, k)
                if m:
                    buf.append(" " * (m.end() - j))
                    j = m.end()
                else:
                    buf.append(run)
                    j = k
            else:
                buf.append(line[j])
                j += 1
        out[i] = "".join(buf)
    doc.masked = out


def parse(path: Path, rel: str, kind: Kind, template: bool) -> Doc:
    doc = Doc(path=path, rel=rel, kind=kind, template=template)
    doc.lines = path.read_text(encoding="utf-8").splitlines()
    mask_body(doc, split_frontmatter(doc))
    for i, line in enumerate(doc.masked):
        m = HEADING_RE.match(line)
        if m:
            doc.headings.append(Heading(len(m.group(1)), m.group(2).strip(), i + 1))
        for lm in INLINE_LINK_RE.finditer(line):
            raw = lm.group(2)
            p, sep, a = raw.partition("#")
            doc.links.append(Link(raw, p, a if sep else None, i + 1))
    return doc


def section(doc: Doc, title: str) -> tuple[Optional[Heading], list[Heading]]:
    """返回二级标题 title 及其下的所有子标题。"""
    start = None
    sub: list[Heading] = []
    for h in doc.headings:
        if start is None:
            if h.level == 2 and h.text == title:
                start = h
        elif h.level <= 2:
            break
        else:
            sub.append(h)
    return start, sub


def req_ids(doc: Doc) -> set[str]:
    _, sub = section(doc, "需求")
    return {h.text.lower() for h in sub if h.level == 3 and REQ_ID_RE.match(h.text)}


def build_index(root: Path) -> Index:
    docs: dict[Path, Doc] = {}
    others: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d != "__pycache__")
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            path = (Path(dirpath) / name).resolve()
            rel = path.relative_to(root).as_posix()
            kind, template = classify(rel)
            if rel == README_TEMPLATE:
                continue
            if kind == Kind.OTHER:
                others.append(path)
            else:
                docs[path] = parse(path, rel, kind, template)

    adr_numbers: dict[str, list[Doc]] = {}
    for doc in docs.values():
        if doc.kind in (Kind.ADR, Kind.ADR_DEPRECATED) and not doc.template:
            m = ADR_NUM_RE.match(doc.path.name)
            if m:
                adr_numbers.setdefault(m.group(1), []).append(doc)

    prd = docs.get((root / "prd.md").resolve())
    review = docs.get((root / "review.md").resolve())
    return Index(
        root=root,
        docs=docs,
        others=others,
        adr_numbers=adr_numbers,
        prd_anchors=req_ids(prd) if prd else set(),
        review_anchors={h.text.lower() for h in review.headings if h.level == 2} if review else set(),
    )


# ---------------------------------------------------------------------------
# 单文档检查
# ---------------------------------------------------------------------------


def check_frontmatter(doc: Doc, idx: Index) -> Iterable[Diag]:
    if doc.kind not in CHECKED_KINDS:
        return
    fm = doc.frontmatter
    if fm is None:
        yield doc.error(1, "缺少 frontmatter")
        return
    expected = FRONTMATTER_KEYS[doc.kind]
    for key in sorted(expected - fm.keys()):
        yield doc.error(1, f"frontmatter 缺少字段 {key}")
    for key in sorted(fm.keys() - expected):
        yield doc.error(fm[key][1], f"frontmatter 不允许字段 {key}")
    for key, want in (("type", FRONTMATTER_TYPE[doc.kind]), ("review", REVIEW_VALUE[doc.kind])):
        if key in fm and fm[key][0] != want:
            yield doc.error(fm[key][1], f"frontmatter {key} 应为 {want}")


def check_adr_status(doc: Doc, idx: Index) -> Iterable[Diag]:
    if doc.kind not in (Kind.ADR, Kind.ADR_DEPRECATED):
        return
    deprecated = doc.kind == Kind.ADR_DEPRECATED
    fm = doc.frontmatter
    if fm is None:
        if deprecated:  # 未经 check_frontmatter 检查
            yield doc.error(1, "缺少 frontmatter")
        return
    if "status" not in fm:
        if deprecated:
            yield doc.error(1, "frontmatter 缺少字段 status")
        return
    value, line = fm["status"]
    word = next((w for w in STATUS_WORDS if value.startswith(w)), None)
    if word is None:
        yield doc.error(line, "status 应以「提议 / 生效 / 废弃」之一开头")
        return
    if "](" in value or SCHEME_RE.search(value) or "://" in value:
        yield doc.error(line, "status 中不使用链接，取代它的 ADR 只写编号")
    if not deprecated:
        if word == "废弃":
            yield doc.error(line, "废弃的 ADR 应移到 adr/deprecated/")
        return
    if word != "废弃":
        yield doc.error(line, "adr/deprecated/ 中只放废弃的 ADR")
        return
    if not DEPRECATED_RE.match(value):
        yield doc.error(line, "废弃需在括号内写明原因，如 废弃（被 0012 取代）")
    own = ADR_NUM_RE.match(doc.path.name)
    for m in SUPERSEDE_RE.finditer(value):
        for num in re.findall(r"\d{4}", m.group(1)):
            if own and num == own.group(1):
                yield doc.error(line, f"ADR 不能被自己取代：{num}")
            elif num not in idx.adr_numbers:
                yield doc.error(line, f"取代它的 ADR {num} 不存在")


def check_structure(doc: Doc, idx: Index) -> Iterable[Diag]:
    if doc.kind not in CHECKED_KINDS:
        return
    h2 = {h.text for h in doc.headings if h.level == 2}
    for title in REQUIRED_SECTIONS[doc.kind]:
        if title not in h2:
            yield doc.error(1, f"缺少章节「{title}」")

    if doc.kind == Kind.PRD:
        yield from check_requirements(doc)
    if doc.kind == Kind.ADR:
        _, sub = section(doc, "备选方案")
        for h in sub:
            if h.level == 3 and not h.text.endswith("（未采纳）"):
                yield doc.error(h.line, "备选方案的标题应以「（未采纳）」结尾")

    if doc.template:
        return
    for line in doc.comment_lines:
        yield doc.error(line, "残留 HTML 注释（模板说明未删除）")
    for i, line in enumerate(doc.masked):
        if line.strip() in RESIDUE_LINES or PLACEHOLDER_RE.search(line):
            yield doc.error(i + 1, "残留模板占位内容")
    for h in doc.headings:
        if NNNN_RE.search(h.text):
            yield doc.error(h.line, "标题中残留模板占位 NNNN")


def check_requirements(doc: Doc) -> Iterable[Diag]:
    head, sub = section(doc, "需求")
    if head is None:
        return
    seen: set[str] = set()
    boundaries = [h.line for h in doc.headings if h.line > head.line] + [len(doc.lines) + 1]
    for h in sub:
        if h.level != 3:
            continue
        if not REQ_ID_RE.match(h.text):
            yield doc.error(h.line, "需求标题只写编号，格式为 F-001")
            continue
        if h.text in seen:
            yield doc.error(h.line, f"需求编号 {h.text} 重复")
        seen.add(h.text)
        end = next(b for b in boundaries if b > h.line)
        block = doc.masked[h.line : end - 1]  # 标题下一行到下一个标题之前
        first = next((line.strip() for line in block if line.strip()), "")
        if not REQ_NAME_RE.match(first):
            yield doc.error(h.line, "需求标题的下一行应为 **名称**")
        for label in ("描述：", "验收："):
            pos = next((k for k, line in enumerate(block) if line.lstrip().startswith(label)), None)
            if pos is None:
                yield doc.error(h.line, f"需求缺少「{label}」")
                continue
            if doc.template:
                continue
            content = [block[pos].lstrip()[len(label) :]]
            for line in block[pos + 1 :]:
                if line.lstrip().startswith(("描述：", "验收：")):
                    break
                content.append(line)
            if not "".join(content).strip():
                yield doc.error(h.line + 1 + pos, f"需求的「{label}」内容为空")


def check_link_syntax(doc: Doc, idx: Index) -> Iterable[Diag]:
    if doc.kind not in CHECKED_KINDS:
        return
    heading_lines = {h.line for h in doc.headings}
    for i, line in enumerate(doc.masked):
        n = i + 1
        if REF_DEF_RE.match(line):
            yield doc.error(n, "不使用引用式链接定义，改用 [文字](路径)")
            continue
        rest = INLINE_LINK_RE.sub(lambda m: " " * len(m.group(0)), line)
        if REF_USE_RE.search(rest):
            yield doc.error(n, "不使用引用式链接，改用 [文字](路径)")
        if BARE_URL_RE.search(rest):
            yield doc.error(n, "裸 URL，应写成 [文字](URL)")
        if not (doc.kind == Kind.PRD and n in heading_lines) and BARE_REQ_RE.search(rest):
            yield doc.error(n, "需求编号应写成链接，如 [F-001](prd.md#f-001)")
        if BARE_ADR_RE.search(rest):
            yield doc.error(n, "ADR 编号应写成链接，如 [0001 xxx](adr/0001-xxx.md)")
        if BARE_PATH_RE.search(rest):
            yield doc.error(n, "裸路径，应写成 [文字](路径)")


def check_links(doc: Doc, idx: Index) -> Iterable[Diag]:
    if doc.kind not in CHECKED_KINDS:
        return
    name = KIND_NAME[doc.kind]
    for link in doc.links:
        if not link.raw:
            yield doc.error(link.line, "链接目标为空")
            continue
        if SCHEME_RE.match(link.raw):
            if doc.kind not in EXTERNAL_ALLOWED:
                yield doc.error(link.line, f"{name} 不引用任何文档，包括外部链接")
            continue
        target = (doc.path.parent / unquote(link.path)).resolve() if link.path else doc.path
        if target == doc.path:
            if link.anchor is None:
                yield doc.error(link.line, "链接指向文档自身")
            elif doc.kind == Kind.PRD and link.anchor not in req_ids(doc):
                yield doc.error(link.line, f"锚点 #{link.anchor} 不存在")
            continue
        try:
            trel = target.relative_to(idx.root).as_posix()
        except ValueError:
            yield doc.error(link.line, f"链接指向文档根目录之外：{link.raw}")
            continue
        if not target.is_file():
            yield doc.error(link.line, f"链接目标不存在：{link.raw}")
            continue
        tkind, ttemplate = classify(trel)
        if ttemplate or tkind == Kind.RULE:
            yield doc.error(link.line, f"不链接规则文件或模板：{link.raw}")
            continue
        if tkind not in ALLOWED_LINKS[doc.kind]:
            yield doc.error(link.line, f"不允许的引用：{name} → {KIND_NAME[tkind]}，{link.raw}")
            continue
        if tkind == Kind.PRD:
            if link.anchor is None:
                yield doc.error(link.line, "引用 PRD 时链接到具体需求，如 prd.md#f-001")
            elif link.anchor not in idx.prd_anchors:
                yield doc.error(link.line, f"PRD 中不存在需求锚点 #{link.anchor}")


# ---------------------------------------------------------------------------
# 全局检查
# ---------------------------------------------------------------------------


def check_adr_numbers(idx: Index) -> Iterable[Diag]:
    for doc in idx.docs.values():
        if doc.kind != Kind.ADR or doc.template:
            continue
        m = ADR_FILE_RE.match(doc.path.name)
        if not m:
            yield doc.error(1, "ADR 文件名应为四位编号加英文 slug，如 0001-storage-engine.md")
            continue
        num = m.group(1)
        if num == "0000":
            yield doc.error(1, "编号 0000 保留给模板")
        h1 = next((h for h in doc.headings if h.level == 1), None)
        if h1 is None:
            yield doc.error(1, "缺少一级标题「NNNN 主题」")
        else:
            tm = ADR_TITLE_RE.match(h1.text)
            if not tm or tm.group(1) != num:
                yield doc.error(h1.line, f"一级标题应以编号 {num} 开头，后接主题")
    for num, docs in sorted(idx.adr_numbers.items()):
        if len(docs) > 1:
            names = "、".join(d.rel for d in docs)
            for doc in docs:
                yield doc.error(1, f"ADR 编号 {num} 重复：{names}")


def check_orphans(idx: Index) -> Iterable[Diag]:
    referenced: set[Path] = set()
    for doc in idx.docs.values():
        if doc.kind not in (Kind.DESIGN, Kind.DESIGN_MODULE, Kind.ADR) or doc.template:
            continue
        for link in doc.links:
            if link.path and not SCHEME_RE.match(link.raw):
                referenced.add((doc.path.parent / unquote(link.path)).resolve())
    self_path = Path(__file__).resolve()
    tools = {self_path, self_path.with_name("test_check.py")}
    for path in idx.others:
        if path not in referenced and path not in tools:
            yield Diag(path, 1, "warning", "其他文档未被设计或 ADR 引用；没有其他用途时应删除")


def git_files(root: Path) -> tuple[Optional[Path], list[str]]:
    """返回 (仓库根目录, 已跟踪和未忽略的文件)；不在 git 仓库中时返回 (None, [])。

    git submodule 的内容不会列出，因此自动视为例外。
    """
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
        ).stdout

    try:
        top = Path(git("rev-parse", "--show-toplevel").strip()).resolve()
        out = git("-C", str(top), "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    except (OSError, subprocess.CalledProcessError):
        return None, []
    return top, sorted({f for f in out.split("\0") if f})


def check_docs_location(idx: Index) -> Iterable[Diag]:
    top, files = git_files(idx.root)
    if top is None:
        return
    for rel in files:
        path = (top / rel).resolve()
        if path.suffix.lower() not in DOC_SUFFIXES or not path.is_file():
            continue
        try:
            path.relative_to(idx.root)
            continue  # docs/ 内
        except ValueError:
            pass
        parts = rel.split("/")
        if len(parts) == 1 and parts[0] in TOP_LEVEL_DOCS:
            continue
        if len(parts) > 1 and parts[0].startswith("."):
            continue  # 工具配置目录
        if any(p in UPSTREAM_DIRS for p in parts[:-1]):
            continue  # 上游 repo
        yield Diag(path, 1, "warning", "docs/ 之外原则上不放文档（例外见 README「文档位置」）；移入 docs/ 或删除")


def check_readme(idx: Index) -> Iterable[Diag]:
    """检查项目根目录的 README.md（docs/ 的上一级）。"""
    project = idx.root.parent
    path = project / "README.md"
    if not path.is_file():
        # 有 PRD 说明模板已用于实际项目；模板本身不要求 README
        if (idx.root / "prd.md").is_file():
            yield Diag(path, 1, "warning", "缺少 README.md，可复制 docs/readme.template.md")
        return
    doc = parse(path, "README.md", Kind.OTHER, False)
    for i, line in enumerate(doc.lines):
        if PLACEHOLDER_RE.search(line):
            yield doc.error(i + 1, "残留模板占位内容")
    for n in doc.comment_lines:
        yield Diag(path, n, "warning", "HTML 注释；如果是模板说明，应删除")
    for link in doc.links:
        if not link.path or SCHEME_RE.match(link.raw):
            continue
        target = (project / unquote(link.path)).resolve()
        if not target.is_relative_to(project):
            yield doc.error(link.line, f"链接指向仓库之外：{link.raw}")
        elif not target.exists():
            yield doc.error(link.line, f"链接目标不存在：{link.raw}")


DOC_CHECKS = [check_frontmatter, check_adr_status, check_structure, check_link_syntax, check_links]
GLOBAL_CHECKS = [check_adr_numbers, check_orphans, check_docs_location, check_readme]


def run_checks(idx: Index) -> list[Diag]:
    diags: list[Diag] = []
    for doc in idx.docs.values():
        if doc.kind == Kind.RULE:
            continue
        if doc.kind in CHECKED_KINDS or doc.kind == Kind.ADR_DEPRECATED:
            # 废弃 ADR 只检查 status，frontmatter 语法问题仍需报告
            diags.extend(doc.diags)
        for check in DOC_CHECKS:
            diags.extend(check(doc, idx))
    for check in GLOBAL_CHECKS:
        diags.extend(check(idx))
    return diags


def check_root(root: Path) -> tuple[list[str], int]:
    """检查 root，返回 (输出行, error 数)。"""
    diags = run_checks(build_index(root))
    diags.sort(key=lambda d: (str(d.path), d.line, d.level, d.msg))
    out = [f"{os.path.relpath(d.path)}:{d.line}: {d.level}: {d.msg}" for d in diags]
    errors = sum(d.level == "error" for d in diags)
    if diags:
        out.append(f"{errors} 个 error，{len(diags) - errors} 个 warning")
    return out, errors


def hook_main(root: Path) -> int:
    """Claude Code PostToolUse hook：stdin 为 hook 的 JSON 输入。

    只在被编辑的文件位于 root 下，或是仓库中的文档时检查。有 error 时把结果写到 stderr
    并返回 2，Claude Code 会把 stderr 反馈给 agent；只有 warning 时返回 0，通过
    additionalContext 反馈，不打断工作；没有问题时静默返回 0。
    """
    try:
        data = json.load(sys.stdin)
        file_path = Path(data["tool_input"]["file_path"])
    except (ValueError, KeyError, TypeError):
        return 0
    if not file_path.is_absolute():
        file_path = Path(data.get("cwd") or ".") / file_path
    file_path = file_path.resolve()
    if not file_path.is_relative_to(root):
        if file_path.suffix.lower() not in DOC_SUFFIXES:
            return 0
        top, _ = git_files(root)
        if top is None or not file_path.is_relative_to(top):
            return 0
    out, errors = check_root(root)
    if errors:
        print("\n".join(out), file=sys.stderr)
        return 2
    if out:
        output = {"hookEventName": "PostToolUse", "additionalContext": "\n".join(out)}
        print(json.dumps({"hookSpecificOutput": output}, ensure_ascii=False))
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="校验 docs/ 文档是否符合 README.md 中的规则。")
    parser.add_argument("root", nargs="?", help="文档根目录，默认为本文件所在目录")
    parser.add_argument("--hook", action="store_true", help="作为 Claude Code PostToolUse hook 运行")
    args = parser.parse_args(argv[1:])
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent
    if not root.is_dir():
        print(f"{args.root}: 不是目录", file=sys.stderr)
        return 2
    if args.hook:
        return hook_main(root)
    out, errors = check_root(root)
    if out:
        print("\n".join(out[:-1]))
        sys.stdout.flush()
        print(out[-1], file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
