#!/usr/bin/env python3
"""iibun v2 修正報告 HTML ビルダー。

直す前と後を並べた自己完結型の 1 枚 HTML（report.html）を生成する。
- 3 タブ表示切替（修正前後を比較 / 修正前 / 修正後）
- デスクトップ左目次 & モバイル開閉 TOC
- 赤（要修正）と黄（要確認）の色分け・ホバーツールチップ
- キャラクター・favicon の SVG data URI 埋め込み
- 未説明の Soft Warning がある場合のみ、控えめな注意セクションを表示
- iibun_cli.py から build(...) を直接呼び出せる（サブプロセス不要）

標準ライブラリのみで動作する（Python 3.9+）。
"""
from __future__ import annotations

import base64
import difflib
import html
import re
from typing import Dict, List, Optional, Tuple

CSS = """
:root{--ink:#333;--muted:#6c6c6c;--line:#dfe6e9;--soft:#f6f8f9;--accent:#1b63ac;--accent-soft:#f0f5fa;
--del:#a23b33;--del-soft:#fbeeec;--ins:#1e7a3c;--ins-soft:#e6f4ea;--fix:#a23b33;--ask:#7a5200;--ask-soft:#fff1cc;--ask-line:#c98a00;
--warn:#7a5200;--warn-soft:#fdf6e3;--warn-line:#e2c478;
--font:"Hiragino Sans","Noto Sans JP","Yu Gothic",system-ui,sans-serif}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);font-family:var(--font);font-size:16px;line-height:1.8;position:relative}
.page{max-width:760px;margin:0 auto;padding:72px 16px 96px;min-width:0}
h1{font-size:24px;line-height:1.4;margin:0 0 8px;font-weight:600}
h2{font-size:18px;margin:48px 0 12px;font-weight:600;padding-bottom:6px;border-bottom:1px solid var(--line);scroll-margin-top:24px}
.lead{color:var(--muted);font-size:14px;margin:0 0 24px}
.chara{position:absolute;top:14px;right:14px;width:32px;height:32px}
.stats{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 8px;padding:0;list-style:none}
.stats li{background:var(--soft);border-radius:6px;padding:8px 14px;font-size:14px}
.stats li.stat-warn{background:var(--warn-soft);color:var(--warn);border:1px solid var(--warn-line)}
.stats b{font-size:20px;font-weight:600;margin-right:4px}
.view{display:flex;gap:0;margin:16px 0 0;font-size:14px;border-bottom:1px solid var(--line)}
.view label{padding:10px 18px;cursor:pointer;color:var(--ink);border:1px solid var(--line);border-bottom:0;border-radius:8px 8px 0 0;background:#fff}
.view label+input+label{margin-left:4px}
.view label:hover{color:var(--ink)}
.view input{position:absolute;opacity:0}
.view input:checked+label{background:var(--ink);color:#fff;font-weight:600;border-color:var(--ink)}
.view input:focus-visible+label{outline:2px solid var(--accent);outline-offset:2px}
.doc{white-space:pre-wrap;word-break:break-word;background:#fff;border:1px solid var(--line);border-top:0;border-radius:0 0 8px 8px;padding:24px}
.en{margin:0 .12em}
.shell{display:grid;grid-template-columns:240px minmax(0,1fr);max-width:1040px;margin:0 auto}
.toc{position:sticky;top:0;align-self:start;max-height:100vh;overflow-y:auto;padding:120px 16px 24px 24px;font-size:14px;line-height:22px;color:var(--muted)}
.toc strong{display:block;margin:0 0 8px;padding:0 12px;color:var(--ink);font-weight:500}
.toc a{display:block;padding:6px 12px;border-radius:6px;color:inherit;text-decoration:none}
.toc a:hover{background:var(--soft);color:var(--ink)}
.toc a.on{background:var(--soft);color:var(--ink);font-weight:600}
.toc-toggle{position:fixed;top:14px;left:14px;z-index:10;display:inline-flex;align-items:center;gap:6px;min-height:32px;padding:5px 10px;border-radius:6px;background:rgba(255,255,255,.94);box-shadow:inset 0 0 0 1px var(--line);color:var(--muted);font-size:12px;cursor:pointer}
.toc-toggle:hover{color:var(--ink)}
.toc-toggle svg{width:16px;height:16px;flex:none}
.toc-toggle .sp{display:none}
.toc-toggle .t-open{display:none}
#toc-off:checked~.toc-toggle .t-open{display:inline-flex}
#toc-off:checked~.toc-toggle .t-close{display:none}
#toc-off:focus-visible~.toc-toggle{outline:2px solid var(--accent);outline-offset:2px}
.toc-toggle span{display:inline-flex;align-items:center;gap:6px}
.toc-toggle .lbl{font-style:normal}
#toc-off{position:fixed;top:0;right:0;width:1px;height:1px;opacity:0;pointer-events:none}
#toc-off:checked~.shell{grid-template-columns:minmax(0,1fr);max-width:760px}
#toc-off:checked~.shell .toc{display:none}
ol.changes li{scroll-margin-top:24px}
ol.changes li:target{background:var(--accent-soft)}
@media (max-width:860px){.page{padding:16px 16px 24px}.chara{position:absolute;top:86px;right:22px;z-index:1}.toc-toggle{top:80px;left:auto;right:16px;bottom:auto;width:44px;height:44px;transition:top .25s;padding:0;border-radius:50%;justify-content:center;background:var(--ink);color:#fff;box-shadow:0 2px 8px rgba(0,0,0,.2)}.toc-toggle:hover{color:#fff}.toc-toggle .sp{width:auto;height:20px}.toc-toggle .lbl{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}.toc-toggle .pc{display:none}.toc-toggle .sp{display:block}.toc-toggle .t-close{display:none}.toc-toggle .t-open{display:inline-flex}#toc-off:checked~.toc-toggle .t-open{display:none}#toc-off:checked~.toc-toggle .t-close{display:inline-flex}
.shell{grid-template-columns:minmax(0,1fr)}.toc{display:none}
#toc-off:checked~.shell .toc{display:block;position:fixed;top:132px;right:16px;left:auto;bottom:auto;width:240px;max-height:60vh;padding:12px 8px;background:#fff;z-index:11;border-radius:10px;box-shadow:0 0 0 1px var(--line),0 6px 20px rgba(0,0,0,.12)}}
del{color:var(--del);background:var(--del-soft);text-decoration-thickness:1px}
ins{color:var(--ins);background:var(--ins-soft);text-decoration:none;border-bottom:1px solid var(--ins)}
.mark{font-size:11px;vertical-align:super;color:var(--fix);margin:0 2px;font-weight:600;position:relative;text-decoration:none}
mark.ask{background:var(--ask-soft);color:inherit;border-bottom:2px dotted var(--ask-line);padding:0 1px}
.mark.ask-no{color:var(--ask)}
.tag{display:inline-block;font-size:12px;line-height:1.5;padding:0 6px;border-radius:4px;margin-right:6px;font-weight:600;vertical-align:1px}
.tag.fix{color:var(--fix);background:var(--del-soft)}.tag.ask{color:var(--ask);background:var(--ask-soft)}.tag.warn{color:var(--warn);background:var(--warn-soft)}
.mark[data-tip]:hover::after{content:attr(data-tip);position:absolute;left:50%;bottom:calc(100% + 6px);transform:translateX(-50%);width:max-content;max-width:min(280px,80vw);padding:6px 9px;border-radius:6px;background:#1f1f1f;color:#fff;font-size:12px;font-weight:400;line-height:1.6;white-space:normal;text-align:left;z-index:20;pointer-events:none;box-shadow:0 4px 12px rgba(0,0,0,.2)}
body:has(#v-after:checked) .doc del{display:none}
body:has(#v-after:checked) .doc ins{background:none;color:inherit;border:0}
body:has(#v-after:checked) .doc .mark:not(.ask-no){display:none}
body:has(#v-before:checked) .doc ins,body:has(#v-before:checked) .doc .mark:not(.ask-no){display:none}
body:has(#v-before:checked) .doc del{background:none;color:inherit;text-decoration:none}
ol.changes{padding-left:0;list-style:none;margin:0}
ol.changes li{border-top:1px dashed var(--line);padding:14px 0}
ol.changes li:first-child{border-top:0;padding-top:4px}
ol.changes .no{color:var(--fix);font-weight:600;margin-right:8px}
ol.asks .no{color:var(--ask)}
ol.changes .pair{margin:6px 0 0;font-size:15px}
ol.changes .why{margin:4px 0 0;font-size:14px;color:var(--muted)}
ul.plain{padding-left:1.2em;margin:0}
.warn-box{background:var(--warn-soft);border:1px solid var(--warn-line);border-radius:8px;padding:12px 16px;font-size:14px;color:var(--ink)}
.warn-box ul{margin:6px 0 0;padding-left:1.2em}
.warn-box li{margin:4px 0}
.adv-edge{background:var(--accent-soft);border-left:3px solid var(--accent);border-radius:0 6px 6px 0;padding:10px 14px;margin:0 0 16px;font-size:14px}
.adv-edge strong{color:var(--accent)}
.adv-list{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:12px}
.adv-card{border:1px solid var(--line);border-left:4px solid var(--accent);border-radius:8px;padding:14px 16px;background:#fff}
.adv-card.is-opt{border-left-color:var(--line)}
.adv-head{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-bottom:6px;font-size:13px}
.tag.adv{color:var(--accent);background:var(--accent-soft)}
.tag.adv-high{color:#fff;background:var(--accent)}
.tag.adv-opt{color:var(--muted);background:var(--soft)}
.adv-sec{display:inline-block;font-size:12px;color:var(--ink);background:var(--soft);border:1px solid var(--line);border-radius:4px;padding:0 6px;line-height:1.5}
.adv-prem{color:var(--muted);font-size:12px}
.adv-body{margin:4px 0 0;font-size:14px}
.adv-eff{margin:6px 0 0;font-size:13px;color:var(--muted)}
@media print{.view,.toc-toggle{display:none}}
"""

TOKEN = re.compile(r"[一-龥々〆ヶ]+[ぁ-ん]*|[ァ-ヴー]+|[ぁ-ん]+|[A-Za-z0-9]+|.", re.S)
LATIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.,:%/_+-]*")
ID_PAREN = re.compile(
    r"\s*[（(](?:[A-Z]-\d+|u?-(?:ng|allow)-\d+|(?:ng|allow)-\d+)(?:[・、 ,]*(?:[A-Z]-\d+|u?-(?:ng|allow)-\d+|(?:ng|allow)-\d+))*[）)]"
)
RULE_ID = re.compile(r"\s*[（(]?\b(?:[A-Z]-\d+|u?-(?:ng|allow)-\d+|(?:ng|allow)-\d+)\b[）)]?\s*")
DOC_RULES = ("M-02", "M-09")


def fine_ops(a: str, b: str) -> List[Tuple[str, str, str]]:
    """2 つの文字列の差を、短い一致を吸収した (equal|change, before, after) の並びにする。"""
    ta, tb = TOKEN.findall(a), TOKEN.findall(b)
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    ops: List[Tuple[str, str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            ops.append(("equal", "".join(ta[i1:i2]), ""))
        else:
            ops.append(("change", "".join(ta[i1:i2]), "".join(tb[j1:j2])))

    merged: List[Tuple[str, str, str]] = []
    for op in ops:
        if (
            merged
            and op[0] == "change"
            and len(merged) >= 2
            and merged[-1][0] == "equal"
            and len(merged[-1][1]) <= 2
            and merged[-2][0] == "change"
        ):
            eq = merged.pop()
            prev = merged.pop()
            merged.append(("change", prev[1] + eq[1] + op[1], prev[2] + eq[1] + op[2]))
        else:
            merged.append(op)

    out: List[Tuple[str, str, str]] = []
    for kind, x, y in merged:
        if kind == "change" and x and y:
            p = 0
            while p < min(len(x), len(y)) and x[p] == y[p]:
                p += 1
            s = 0
            while s < min(len(x), len(y)) - p and x[-1 - s] == y[-1 - s]:
                s += 1
            if p:
                out.append(("equal", x[:p], ""))
            out.append(("change", x[p:len(x) - s], y[p:len(y) - s]))
            if s:
                out.append(("equal", x[len(x) - s:], ""))
        else:
            out.append((kind, x, y))
    return out


def esc(text: str) -> str:
    """内部 ID 括弧を外し、英数字に小さな余白を付けて HTML エスケープする。"""
    text = ID_PAREN.sub("", text)
    out, pos = [], 0
    for m in LATIN.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        out.append(f'<span class="en">{html.escape(m.group(0))}</span>')
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


def _body_esc(text: str) -> str:
    out, pos = [], 0
    for m in LATIN.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        out.append(f'<span class="en">{html.escape(m.group(0))}</span>')
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


def section(record: str, no: int) -> List[str]:
    m = re.search(rf"^## {no}\..*?$(.*?)(?=^## \d\.|\Z)", record, re.M | re.S)
    if not m:
        return []
    return [ln[2:].strip() for ln in m.group(1).split("\n") if ln.startswith("- ")]


def ask_text(f: dict) -> str:
    """要確認の指摘を利用者向けの 1 文にする（内部 ID や用語は出さない）。"""
    note = str(f.get("note", ""))
    m = re.search(r"置き換え: ([^｜]+)", note)
    if f.get("rule") == "W-01" and m:
        return f"「{f.get('text', '')}」は「{m.group(1).split('／')[0].strip()}」とも書けます（表記の揺れ。本文は変えていません）。"
    if f.get("rule") == "M-03":
        k = re.search(r"「(.+?)」に開く", note)
        if k:
            return f"「{f.get('text', '')}」は「{k.group(1)}」とも書けます（表記の揺れ。本文は変えていません）。"
        return f"「{f.get('text', '')}」は、かなに開く候補です（本文は変えていません）。"
    t = RULE_ID.sub("", note.split("｜")[0]).strip()
    return t or "書き手に確かめてください。"


def pick_asks(findings: Optional[List[dict]], n: int) -> List[dict]:
    seen, out = set(), []
    for f in findings or []:
        if not isinstance(f, dict) or f.get("action") != "flag" or not isinstance(f.get("span"), dict):
            continue
        s0, e0 = f["span"].get("start"), f["span"].get("end")
        if not (isinstance(s0, int) and isinstance(e0, int) and 0 <= s0 < e0 <= n) or (s0, e0) in seen:
            continue
        seen.add((s0, e0))
        out.append({
            "start": s0,
            "end": e0,
            "text": ask_text(f),
            "inline": f.get("rule") not in DOC_RULES,
        })
    return sorted(out, key=lambda a: (a["start"], a["end"]))


def data_uri(svg_text: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg_text.encode("utf-8")).decode("ascii")


def build(
    orig: str,
    final: str,
    changes: List[dict],
    record: str,
    title: str = "",
    character: str = "",
    icon: str = "",
    findings: Optional[List[dict]] = None,
    soft_warnings: Optional[List[dict]] = None,
    edge: Optional[List[str]] = None,
    proposals: Optional[List[dict]] = None,
) -> str:
    """修正報告の 1 枚 HTML を生成して文字列で返す。"""
    chara_img = f'<img class="chara" src="{character}" alt="iibun" width="32" height="32">' if character else ""
    favicon = f'<link rel="icon" type="image/svg+xml" href="{icon}">' if icon else ""

    ops = difflib.SequenceMatcher(None, orig, final, autojunk=False).get_opcodes()

    def to_final(i: int, end: bool) -> int:
        for tag, i1, i2, j1, j2 in ops:
            if tag == "insert" and i1 == i2 == i:
                return j2 if end else j1
        for tag, i1, i2, j1, j2 in ops:
            if tag == "equal" and i1 <= i <= i2:
                return j1 + (i - i1)
            if i1 <= i <= i2:
                if i == i1:
                    return j1
                if i == i2:
                    return j2
                return j2 if end else j1
        return len(final)

    spans: List[Tuple[int, int, Optional[dict]]] = []
    for c in sorted((c for c in changes if isinstance(c.get("orig"), dict)), key=lambda c: c["orig"]["start"]):
        s0, e0 = c["orig"]["start"], c["orig"]["end"]
        if spans and s0 < spans[-1][1]:
            s0 = spans[-1][1]
        if e0 < s0:
            e0 = s0
        spans.append((s0, e0, c))
    for tag, i1, i2, j1, j2 in ops:
        if tag != "equal" and not any(a < i2 and i1 < b or (i1 == i2 and a <= i1 <= b) for a, b, _ in spans):
            spans.append((i1, i2, None))
    spans.sort(key=lambda t: (t[0], t[1]))

    groups: List[dict] = []
    jpos = 0
    for s0, e0, c in spans:
        j1 = max(to_final(s0, end=False), jpos)
        j2 = max(to_final(e0, end=True), j1)
        if orig[s0:e0] == final[j1:j2]:
            continue
        groups.append({"change": c, "i1": s0, "i2": e0, "j1": j1, "j2": j2})
        jpos = j2

    merged: List[dict] = []
    pi = pj = 0
    for g in groups:
        if merged and orig[pi:g["i1"]] != final[pj:g["j1"]]:
            m = merged[-1]
            m["i2"], m["j2"] = g["i2"], g["j2"]
            m["change"] = m["change"] or g["change"]
            m.setdefault("extra", []).append(g["change"])
        else:
            merged.append(dict(g))
        pi, pj = merged[-1]["i2"], merged[-1]["j2"]
    groups = merged

    for g, h in zip(groups, groups[1:]):
        while g["i2"] == h["i1"] and g["j2"] == h["j1"] and h["j1"] < h["j2"]:
            ch = final[h["j1"]]
            if orig[g["i1"]:g["i2"]].endswith(ch) and not final[g["j1"]:g["j2"]].endswith(ch):
                g["j2"] += 1
                h["j1"] += 1
            else:
                break

    asks = [
        a for a in pick_asks(findings, len(orig))
        if not any(
            a["start"] < g["i2"] and g["i1"] < a["end"]
            or (g["i1"] == g["i2"] and a["start"] < g["i1"] < a["end"])
            for g in groups
        )
    ]
    for k, a in enumerate(asks, 1):
        a["no"] = k

    def plain(a0: int, b0: int) -> str:
        o, p0 = [], a0
        for a in asks:
            if a["inline"] and a0 <= a["start"] and a["end"] <= b0 and a["start"] >= p0:
                tip = html.escape(a["text"], quote=True)
                o.append(_body_esc(orig[p0:a["start"]]))
                o.append(
                    f'<mark class="ask">{_body_esc(orig[a["start"]:a["end"]])}</mark>'
                    f'<a class="mark ask-no" href="#a{a["no"]}" id="q{a["no"]}" data-tip="{tip}">確{a["no"]}</a>'
                )
                p0 = a["end"]
        o.append(_body_esc(orig[p0:b0]))
        return "".join(o)

    out, pos, items = [], 0, []
    for n, g in enumerate(groups, 1):
        c = g["change"]
        i1, i2, j1, j2 = g["i1"], g["i2"], g["j1"], g["j2"]
        a, b = orig[i1:i2], final[j1:j2]
        out.append(plain(pos, i1))
        for kind, x, y in fine_ops(a, b):
            if kind == "equal":
                out.append(_body_esc(x))
            else:
                if x:
                    out.append(f"<del>{_body_esc(x)}</del>")
                if y:
                    out.append(f"<ins>{_body_esc(y)}</ins>")
        reasons = [x.get("reason", "") for x in [c] + g.get("extra", []) if x and x.get("reason")]
        reason = " ".join(dict.fromkeys(reasons))
        tip = html.escape(ID_PAREN.sub("", reason), quote=True)
        out.append(f'<a class="mark" href="#c{n}" id="m{n}" data-tip="{tip}">{n}</a>')
        pos = i2
        items.append((n, reason, a, b))
    out.append(plain(pos, len(orig)))

    policy = section(record, 2)
    kept = [x for x in section(record, 4) if x != "なし"]
    ask = [x for x in section(record, 5) if x != "なし"]

    unexplained = [
        w for w in (soft_warnings or [])
        if isinstance(w, dict) and not w.get("explained") and w.get("detail")
    ]

    def li(xs: List[str]) -> str:
        return "".join(f"<li>{esc(x)}</li>" for x in xs) or "<li>ありません。</li>"

    rows = []
    for n, reason, a, b in items:
        pair = (f"<del>{_body_esc(a)}</del>" if a else "") + " → " + (f"<ins>{_body_esc(b)}</ins>" if b else "（削除しました）")
        rows.append(
            f'<li id="c{n}"><span class="tag fix">要修正</span><span class="no">{n}</span><p class="pair">{pair}</p>'
            + (f'<p class="why">{esc(reason)}</p>' if reason else "")
            + "</li>"
        )

    ask_rows = "".join(
        f'<li id="a{a["no"]}"><span class="tag ask">要確認</span><span class="no">確{a["no"]}</span>'
        f'<p class="pair">{_body_esc(orig[a["start"]:a["end"]]) if a["inline"] else "（文書全体）"}</p>'
        f'<p class="why">{esc(a["text"])}</p></li>'
        for a in asks
    )
    ask_stat = f'<li>要確認: <b>{len(asks)}</b>ヶ所</li>' if asks else ""
    warn_stat = f'<li class="stat-warn">自動検査の注意: <b>{len(unexplained)}</b>件</li>' if unexplained else ""
    warn_toc = '<a href="#s-warn">自動検査の注意</a>' if unexplained else ""
    warn_section = ""
    if unexplained:
        w_items = "".join(
            f"<li>{esc(RULE_ID.sub('', str(w.get('detail', ''))).strip())}</li>"
            for w in unexplained
        )
        warn_section = (
            '<section><h2 id="s-warn">自動検査の注意</h2>'
            f'<div class="warn-box"><span class="tag warn">注意</span>念のためご確認ください。<ul>{w_items}</ul></div>'
            "</section>"
        )

    edge_clean = [str(e).strip() for e in (edge or []) if str(e).strip()][:2]
    prop_clean = [p for p in (proposals or []) if isinstance(p, dict)][:3]
    adv_stat = f'<li>編集提案: <b>{len(prop_clean)}</b>件</li>' if prop_clean else ""
    adv_toc = '<a href="#s-advise">追加の編集提案</a>' if (edge_clean or prop_clean) else ""
    adv_section = ""
    if edge_clean or prop_clean:
        edge_html = (
            '<div class="adv-edge"><strong>この文章の核（残すべき良さ）:</strong> '
            + " ／ ".join(esc(e) for e in edge_clean)
            + "</div>"
        ) if edge_clean else ""
        cards = []
        for idx, pr in enumerate(prop_clean, start=1):
            prio = str(pr.get("priority", "")).strip().lower()
            tsec = str(pr.get("target_section", "")).strip()
            topic = str(pr.get("topic", "")).strip()
            prem = str(pr.get("premise", "")).strip()
            diag = str(pr.get("diagnosis", "")).strip()
            prop = str(pr.get("proposal", "")).strip()
            eff = str(pr.get("expected_effect", "")).strip()
            prio_tag = (
                '<span class="tag adv-high">重要</span>'
                if prio == "high"
                else ('<span class="tag adv-opt">任意</span>' if prio == "optional" else "")
            )
            card_cls = "adv-card is-opt" if prio == "optional" else "adv-card"
            cards.append(
                f'<li class="{card_cls}">'
                f'<div class="adv-head"><span class="tag adv">提案 {idx}</span>{prio_tag}'
                + (f'<b>{esc(topic)}</b>' if topic else "")
                + (f'<span class="adv-sec">{esc(tsec)}</span>' if tsec else "")
                + (f'<span class="adv-prem">前提: {esc(prem)}</span>' if prem else "")
                + "</div>"
                + (f'<p class="adv-body"><b>現状:</b> {esc(diag)}</p>' if diag else "")
                + (f'<p class="adv-body"><b>提案:</b> {esc(prop)}</p>' if prop else "")
                + (f'<p class="adv-eff">期待効果: {esc(eff)}</p>' if eff else "")
                + "</li>"
            )
        list_html = (
            f'<ol class="adv-list">{"".join(cards)}</ol>'
            if cards
            else '<p class="lead">構成・論点レベルでの追加提案はありません（現行の設計で十分に機能しています）。</p>'
        )
        adv_section = (
            '<section><h2 id="s-advise">追加の編集提案</h2>'
            '<p class="lead">※本文には反映していません。「追加の編集提案も反映して」と指示していただければ、そのまま反映作業を行なうことができます。</p>'
            f"{edge_html}{list_html}</section>"
        )

    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>iibun 修正報告</title>{favicon}<style>{CSS}</style></head>
<body>
{chara_img}<input type="checkbox" id="toc-off"><label class="toc-toggle" for="toc-off" title="目次"><span class="t-close"><svg class="sp" viewBox="0 0 26 18" aria-hidden="true"><path d="M3 4.5h1.2M3 9h1.2M3 13.5h1.2M7 4.5h9M7 9h9M7 13.5h9" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M19.5 10.5l2.5-2.5 2.5 2.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg><svg class="pc" viewBox="0 0 16 16" aria-hidden="true"><rect x="1.5" y="2.5" width="13" height="11" rx="2" fill="none" stroke="currentColor"/><line x1="6" y1="2.5" x2="6" y2="13.5" stroke="currentColor"/><path d="M11 6l-2 2 2 2" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"/></svg><em class="lbl">目次を閉じる</em></span><span class="t-open"><svg class="sp" viewBox="0 0 26 18" aria-hidden="true"><path d="M3 4.5h1.2M3 9h1.2M3 13.5h1.2M7 4.5h9M7 9h9M7 13.5h9" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M19.5 8l2.5 2.5 2.5-2.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg><svg class="pc" viewBox="0 0 16 16" aria-hidden="true"><rect x="1.5" y="2.5" width="13" height="11" rx="2" fill="none" stroke="currentColor"/><line x1="6" y1="2.5" x2="6" y2="13.5" stroke="currentColor"/><path d="M9 6l2 2-2 2" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"/></svg><em class="lbl">目次を開く</em></span></label>
<div class="shell">
<nav class="toc" aria-label="目次"><strong>目次</strong>
<a href="#s-policy">編集方針</a><a href="#s-body">修正前後の本文</a><a href="#s-changes">修正点</a><a href="#s-asks">要確認の箇所</a><a href="#s-ask">確認事項</a><a href="#s-kept">申し送り事項</a>{warn_toc}{adv_toc}</nav>
<main class="page">
<section class="head"><div class="head-main"><h1><span class="en">iibun</span> 修正報告</h1>
<p class="lead">skill「<span class="en">iibun</span>」を適用した結果をご報告します。{('<br>' + esc(title)) if title else ''}</p>
<ul class="stats"><li><b>{len(orig)}</b>字 → <b>{len(final)}</b>字</li><li>修正箇所: <b>{len(items)}</b>ヶ所</li><li>確認事項: <b>{len(ask)}</b>点</li>{ask_stat}{warn_stat}{adv_stat}</ul></div></section>
<section><h2 id="s-policy">編集方針</h2><ul class="plain">{li(policy)}</ul></section>
<section><h2 id="s-body">修正前後の本文</h2>
<div class="view" role="radiogroup" aria-label="表示の切り替え">
<input type="radio" name="v" id="v-both" checked><label for="v-both">修正前後を比較</label>
<input type="radio" name="v" id="v-before"><label for="v-before">修正前</label>
<input type="radio" name="v" id="v-after"><label for="v-after">修正後</label>
</div>
<div class="doc">{''.join(out)}</div></section>
<section><h2 id="s-changes">修正点</h2><ol class="changes">{''.join(rows) or '<li>ありません。</li>'}</ol></section>
<section><h2 id="s-asks">要確認の箇所</h2><ol class="changes asks">{ask_rows or '<li>ありません。</li>'}</ol></section>
<section><h2 id="s-ask">確認事項</h2><ul class="plain">{li(ask)}</ul></section>
<section><h2 id="s-kept">申し送り事項</h2><ul class="plain">{li(kept)}</ul></section>
{warn_section}
{adv_section}
</main></div>
<script>
(()=>{{const links=[...document.querySelectorAll('.toc a')];const map=new Map(links.map(a=>[a.getAttribute('href').slice(1),a]));
const heads=[...map.keys()].map(id=>document.getElementById(id)).filter(Boolean);
const pick=()=>{{let cur=heads[0];for(const h of heads){{if(h.getBoundingClientRect().top<=window.innerHeight*0.3)cur=h;}}links.forEach(a=>a.classList.toggle('on',map.get(cur.id)===a));}};
links.forEach(a=>a.addEventListener('click',()=>{{if(matchMedia('(max-width:860px)').matches)document.getElementById('toc-off').checked=false;}}));
const chara=document.querySelector('.chara'),btn=document.querySelector('.toc-toggle');
const place=()=>{{if(!chara||!btn)return;if(!matchMedia('(max-width:860px)').matches){{chara.style.top='';return;}}const b=btn.getBoundingClientRect(),base=(chara.offsetParent||document.body).getBoundingClientRect();chara.style.top=(b.top+(b.height-chara.offsetHeight)/2-base.top)+'px';}};
const again=()=>{{if(scrollY<1)place();}};again();[300,1000,2000,3500].forEach(t=>setTimeout(again,t));new MutationObserver(again).observe(document.body,{{attributes:true}});new MutationObserver(again).observe(document.documentElement,{{attributes:true}});addEventListener('resize',again);
addEventListener('scroll',pick,{{passive:true}});addEventListener('resize',pick);pick();}})();
</script>
</body></html>
"""
