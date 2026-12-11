#!/usr/bin/env python3
"""iibun 独自の Markdown 構造・保護区間解析モジュール（標準ライブラリのみ）。

推敲・機械検出・ハードゲート検査で共有する構造解析（`analyze_markdown`）を提供する。
- 行単位の種別分類（frontmatter / code / heading / table / quote / list / blank / paragraph）
- ブロック単位のグルーピング
- 保護区間（frontmatter / code / inline_code / autolink / link_destination / bare_url / html_tag / list_marker）
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_HEADING_RE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+|$)")
_QUOTE_RE = re.compile(r"^ {0,3}>[ \t]?")
_LIST_RE = re.compile(r"^([ \t]*(?:[-+*]|\d{1,9}[.)])[ \t]+)")
_TABLE_DELIM_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")

_AUTOLINK_RE = re.compile(r"<(?:https?://[^<>\s]+|mailto:[^<>\s]+|[^<>\s@]+@[^<>\s@]+\.[^<>\s@]+)>")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_HTML_TAG_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s+[^<>]*)?/?>")
_BARE_URL_RE = re.compile(r"https?://[^\s<>()\[\]\"'`]+")


def _split_lines_with_offsets(text: str) -> List[Tuple[int, int, int, str]]:
    """各行を (line_no_1based, start, end_without_nl, raw_without_nl) で返す。"""
    out: List[Tuple[int, int, int, str]] = []
    pos = 0
    for idx, chunk in enumerate(text.splitlines(keepends=True), start=1):
        raw = chunk.rstrip("\r\n")
        out.append((idx, pos, pos + len(raw), raw))
        pos += len(chunk)
    if not out and text == "":
        return []
    return out


def _is_table_row(raw: str) -> bool:
    s = raw.strip()
    return "|" in s and len(s) >= 2


def _find_inline_code_spans(raw: str, base: int) -> List[Tuple[int, int]]:
    """1 行内のバッククォートによるインラインコード区間を CommonMark 風に抽出する。"""
    spans: List[Tuple[int, int]] = []
    i = 0
    n = len(raw)
    while i < n:
        if raw[i] != "`":
            i += 1
            continue
        j = i
        while j < n and raw[j] == "`":
            j += 1
        tick_len = j - i
        # 同じ長さの閉じバッククォート列を探す
        k = j
        found = -1
        while k < n:
            if raw[k] == "`":
                m = k
                while m < n and raw[m] == "`":
                    m += 1
                if (m - k) == tick_len:
                    found = m
                    break
                k = m
            else:
                k += 1
        if found != -1:
            spans.append((base + i, base + found))
            i = found
        else:
            i = j
    return spans


def _in_any(s: int, e: int, spans: List[Tuple[int, int]]) -> bool:
    return any(a <= s and e <= b for a, b in spans)


def _find_link_destinations(raw: str, base: int, code_spans: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    """`[label](dest)` の dest 部分（括弧入れ子・タイトル対応）の区間を返す。"""
    out: List[Tuple[int, int]] = []
    i = 0
    n = len(raw)
    while i < n:
        pos = raw.find("](", i)
        if pos == -1:
            break
        if _in_any(base + pos, base + pos + 2, code_spans):
            i = pos + 2
            continue
        p = pos + 2
        while p < n and raw[p] in " \t":
            p += 1
        if p >= n:
            break
        dest_start = p
        if raw[p] == "<":
            close = raw.find(">", p + 1)
            if close != -1:
                out.append((base + p + 1, base + close))
                i = close + 1
                continue
        depth = 0
        while p < n:
            ch = raw[p]
            if ch == "\\" and p + 1 < n:
                p += 2
                continue
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    break
                depth -= 1
            elif ch in " \t":
                break
            p += 1
        if p > dest_start and p < n:
            out.append((base + dest_start, base + p))
        i = max(p + 1, pos + 2)
    return out


def analyze_markdown(text: str) -> Dict[str, object]:
    """Markdown テキストを解析し、lines・blocks・protected_spans を返す。"""
    raw_lines = _split_lines_with_offsets(text)
    n_lines = len(raw_lines)
    lines: List[Dict[str, object]] = []
    protected: List[Tuple[int, int, str]] = []

    # 1. 先頭 YAML フロントマター（--- ... ---）を判定
    fm_end_idx = -1
    if n_lines >= 2 and raw_lines[0][3].strip() == "---":
        for j in range(1, n_lines):
            if raw_lines[j][3].strip() in ("---", "..."):
                fm_end_idx = j
                break

    # 2. 行ごとのブロック種別を確定
    in_fence: Optional[Tuple[str, int]] = None
    idx = 0
    while idx < n_lines:
        lno, start, end, raw = raw_lines[idx]
        if idx <= fm_end_idx:
            lines.append({
                "line": lno, "start": start, "end": end, "raw": raw,
                "kind": "frontmatter", "content_start": start, "content": raw,
            })
            protected.append((start, end, "frontmatter"))
            idx += 1
            continue

        if in_fence is not None:
            ch, length = in_fence
            lines.append({
                "line": lno, "start": start, "end": end, "raw": raw,
                "kind": "code", "content_start": start, "content": raw,
            })
            protected.append((start, end, "code"))
            if re.match(rf"^ {{0,3}}{re.escape(ch)}{{{length},}}[ \t]*$", raw):
                in_fence = None
            idx += 1
            continue

        m_fence = _FENCE_OPEN_RE.match(raw)
        if m_fence and not (m_fence.group(1)[0] == "`" and "`" in m_fence.group(2)):
            in_fence = (m_fence.group(1)[0], len(m_fence.group(1)))
            lines.append({
                "line": lno, "start": start, "end": end, "raw": raw,
                "kind": "code", "content_start": start, "content": raw,
            })
            protected.append((start, end, "code"))
            idx += 1
            continue

        if not raw.strip():
            lines.append({
                "line": lno, "start": start, "end": end, "raw": raw,
                "kind": "blank", "content_start": start, "content": "",
            })
            idx += 1
            continue

        # Markdown 表（ヘッダ行 + 区切り行 + 後続データ行）
        if idx + 1 < n_lines and _is_table_row(raw) and _TABLE_DELIM_RE.match(raw_lines[idx + 1][3]):
            for t_idx in (idx, idx + 1):
                tlno, ts, te, traw = raw_lines[t_idx]
                lines.append({
                    "line": tlno, "start": ts, "end": te, "raw": traw,
                    "kind": "table", "content_start": ts, "content": traw,
                })
            idx += 2
            while idx < n_lines and _is_table_row(raw_lines[idx][3]) and raw_lines[idx][3].strip():
                tlno, ts, te, traw = raw_lines[idx]
                lines.append({
                    "line": tlno, "start": ts, "end": te, "raw": traw,
                    "kind": "table", "content_start": ts, "content": traw,
                })
                idx += 1
            continue

        if _HEADING_RE.match(raw):
            lines.append({
                "line": lno, "start": start, "end": end, "raw": raw,
                "kind": "heading", "content_start": start, "content": raw,
            })
            idx += 1
            continue

        m_quote = _QUOTE_RE.match(raw)
        if m_quote:
            cs = start + m_quote.end()
            lines.append({
                "line": lno, "start": start, "end": end, "raw": raw,
                "kind": "quote", "content_start": cs, "content": raw[m_quote.end():],
            })
            idx += 1
            continue

        m_list = _LIST_RE.match(raw)
        if m_list:
            cs = start + m_list.end()
            lines.append({
                "line": lno, "start": start, "end": end, "raw": raw,
                "kind": "list", "content_start": cs, "content": raw[m_list.end():],
            })
            protected.append((start, cs, "list_marker"))
            idx += 1
            continue

        lines.append({
            "line": lno, "start": start, "end": end, "raw": raw,
            "kind": "paragraph", "content_start": start, "content": raw,
        })
        idx += 1

    # 3. 連続する同種行をブロックへまとめる（heading は 1 行 1 ブロック）
    blocks: List[Dict[str, object]] = []
    for ln in lines:
        k = str(ln["kind"])
        if k == "blank":
            continue
        if blocks and blocks[-1]["kind"] == k and k != "heading":
            blocks[-1]["lines"].append(ln)  # type: ignore[union-attr]
        else:
            blocks.append({"kind": k, "lines": [ln]})

    # 4. 非コード行のインライン保護区間（インラインコード・autolink・link_destination・bare_url・HTML）
    code_or_fm = [(s, e) for s, e, k in protected if k in ("code", "frontmatter")]
    for m in _HTML_COMMENT_RE.finditer(text):
        if not _in_any(m.start(), m.end(), code_or_fm):
            protected.append((m.start(), m.end(), "html_tag"))

    for ln in lines:
        if ln["kind"] in ("code", "frontmatter", "blank"):
            continue
        start = int(ln["start"])
        raw = str(ln["raw"])

        ic_spans = _find_inline_code_spans(raw, start)
        for s, e in ic_spans:
            protected.append((s, e, "inline_code"))

        link_dests = _find_link_destinations(raw, start, ic_spans)
        for s, e in link_dests:
            protected.append((s, e, "link_destination"))

        taken = ic_spans + link_dests
        for m in _AUTOLINK_RE.finditer(raw):
            s, e = start + m.start(), start + m.end()
            if not _in_any(s, e, taken):
                protected.append((s, e, "autolink"))
                taken.append((s, e))

        for m in _BARE_URL_RE.finditer(raw):
            s, e = start + m.start(), start + m.end()
            if not _in_any(s, e, taken):
                protected.append((s, e, "bare_url"))
                taken.append((s, e))

        for m in _HTML_TAG_RE.finditer(raw):
            s, e = start + m.start(), start + m.end()
            if not _in_any(s, e, taken):
                protected.append((s, e, "html_tag"))

    protected.sort(key=lambda t: (t[0], t[1], t[2]))
    return {
        "lines": lines,
        "blocks": blocks,
        "protected_spans": protected,
    }
