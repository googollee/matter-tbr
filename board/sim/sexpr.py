# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
"""最小的 S 表达式解析器,够读 KiCad 的 .kicad_pcb。

结果是嵌套列表:原子(包括带引号的字符串)都是 str,括号是 list。
"""


def parse(text):
    tokens = _tokenize(text)
    pos = 0
    stack = []
    result = None
    while pos < len(tokens):
        t = tokens[pos]
        pos += 1
        if t == "(":
            stack.append([])
        elif t == ")":
            if not stack:
                raise ValueError("括号不匹配:多出一个 )")
            done = stack.pop()
            if stack:
                stack[-1].append(done)
            else:
                result = done
        else:
            if not stack:
                raise ValueError(f"括号外有内容:{t!r}")
            stack[-1].append(t)
    if stack:
        raise ValueError("括号不匹配:缺少 )")
    if result is None:
        raise ValueError("空文件")
    return result


def _tokenize(text):
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c in "()":
            out.append(c)
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    j += 1
                buf.append(text[j])
                j += 1
            if j >= n:
                raise ValueError("字符串没有结束引号")
            out.append("".join(buf))
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in " \t\r\n()":
                j += 1
            out.append(text[i:j])
            i = j
    return out


def children(node, head):
    """node 下所有以 head 开头的子列表。"""
    return [c for c in node if isinstance(c, list) and c and c[0] == head]


def child(node, head):
    r = children(node, head)
    return r[0] if r else None
