#!/usr/bin/env python3
"""iibun --advise 用の決定論マクロ計測モジュール（標準ライブラリのみ）。

上位編集提案（非破壊）の判断材料として、以下を機械計測する:
1. 見出しツリー（Markdown #・全角数字見出し・■見出しに対応）と節ごとの文字数・比率
2. 文長の分布（平均・中央値・標準偏差 SD・短文率 <=25字・長文率 >=80字）
3. 形式別の構造シグナル（推奨・デメリット・期限・表・リスト・導入長）
4. 大域の気づきヒント（hints）
"""
import math
import re
from statistics import median
from typing import Dict, List, Tuple

import iibun_markdown as mv

_MD_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_NUM_HEADING = re.compile(r"^\s*[０-９\d]{1,2}[．.]\s*(.+?)\s*$")
_SQ_HEADING = re.compile(r"^\s*■\s*(.+?)\s*$")
_SENT_SPLIT = re.compile(r"[。！？!?]+")

_RECOMMEND_RE = re.compile(r"推奨|おすすめ|案[A-Za-zＡ-Ｚ1-3１-３].*(?:採|推|選)|結論(?:として|は)")
_DEMERIT_RE = re.compile(r"デメリット|懸念|リスク|課題|負担|副作用|注意点|制約|未確認|未確定")
_DEADLINE_RE = re.compile(
    r"期限|までに|見直し(?:時期|時点|日|期限|予定)|目処|めど|締切|締め切り|回答(?:日|期限)|(?:実施|開始|公開|反映|完了|決定|回答)予定"
)
_CHECKLIST_RE = re.compile(r"^\s*(?:[-*+]\s*\[[ xX]\]|\d+[.)]\s+)", re.M)
_TABLE_RE = re.compile(r"^\s*\|.+\|\s*$", re.M)


def _extract_sections(text: str, analysis: Dict) -> List[Dict[str, object]]:
    """見出し単位の節リストと各節の文字数・全体比率を算出する。"""
    code_lines = set()
    for blk in analysis.get("blocks", []):
        if blk.get("kind") in ("code", "frontmatter"):
            for ln in blk.get("lines", []):
                code_lines.add(int(ln["line"]))

    lines = text.splitlines(keepends=True)
    headings: List[Tuple[int, int, str]] = []  # (line_idx_0, level, title)
    for i, raw in enumerate(lines):
        if (i + 1) in code_lines:
            continue
        stripped = raw.strip()
        if not stripped:
            continue
        m_md = _MD_HEADING.match(stripped)
        if m_md:
            headings.append((i, len(m_md.group(1)), m_md.group(2).strip()))
            continue
        m_num = _NUM_HEADING.match(stripped)
        if m_num and len(stripped) <= 45 and "。" not in stripped:
            headings.append((i, 2, stripped))
            continue
        m_sq = _SQ_HEADING.match(stripped)
        if m_sq and len(stripped) <= 45 and "。" not in stripped:
            headings.append((i, 2, m_sq.group(1).strip()))

    total_chars = max(len(text.strip()), 1)
    sections: List[Dict[str, object]] = []

    if not headings:
        sections.append({
            "index": 1,
            "line": 1,
            "level": 0,
            "title": "（見出しなし・本文全体）",
            "chars": len(text.strip()),
            "ratio": 1.0,
        })
        return sections

    # 最初の見出しより前の導入部
    if headings[0][0] > 0:
        intro = "".join(lines[:headings[0][0]]).strip()
        if intro:
            sections.append({
                "index": 0,
                "line": 1,
                "level": 0,
                "title": "（導入・最初の見出し前）",
                "chars": len(intro),
                "ratio": round(len(intro) / total_chars, 3),
            })

    for idx, (line_idx, level, title) in enumerate(headings):
        end_idx = headings[idx + 1][0] if idx + 1 < len(headings) else len(lines)
        body = "".join(lines[line_idx:end_idx]).strip()
        c = len(body)
        sections.append({
            "index": idx + 1,
            "line": line_idx + 1,
            "level": level,
            "title": title,
            "chars": c,
            "ratio": round(c / total_chars, 3),
        })
    return sections


def _sentence_lengths(text: str, analysis: Dict) -> List[int]:
    """コード・表・見出しを除いた地の文・箇条書きの文長リストを返す。"""
    lengths: List[int] = []
    for blk in analysis.get("blocks", []):
        if blk.get("kind") not in ("paragraph", "list"):
            continue
        chunk = "\n".join(ln.get("content", "") for ln in blk.get("lines", []))
        for part in _SENT_SPLIT.split(chunk):
            s = re.sub(r"\s+", "", part).strip()
            if len(s) >= 2:
                lengths.append(len(s))
    return lengths


def analyze_macro(text: str, style: str = "general", intent: str = "") -> Dict[str, object]:
    """文書全体の大域メトリクスと編集提案用ヒントを返す。"""
    analysis = mv.analyze_markdown(text)
    sections = _extract_sections(text, analysis)
    lengths = _sentence_lengths(text, analysis)

    if lengths:
        avg = round(sum(lengths) / len(lengths), 1)
        med = round(float(median(lengths)), 1)
        var = sum((x - avg) ** 2 for x in lengths) / len(lengths)
        sd = round(math.sqrt(var), 1)
        short_ratio = round(sum(1 for x in lengths if x <= 25) / len(lengths), 3)
        long_ratio = round(sum(1 for x in lengths if x >= 80) / len(lengths), 3)
        max_len = max(lengths)
    else:
        avg = med = sd = short_ratio = long_ratio = 0.0
        max_len = 0

    intro_ratio = 0.0
    if sections and sections[0]["level"] == 0 and len(sections) > 1:
        intro_ratio = float(sections[0]["ratio"])

    # 見出し階層が混在する場合（例: H1タイトル＋H2節群）は、最頻の同階層兄弟節同士で均等度を測る
    content_secs = [s for s in sections if int(s["level"]) > 0]
    level_groups: Dict[int, List[Dict[str, object]]] = {}
    for s in content_secs:
        level_groups.setdefault(int(s["level"]), []).append(s)
    multi_groups = [(lv, grp) for lv, grp in level_groups.items() if len(grp) >= 2]
    peer_secs = max(multi_groups, key=lambda kv: (len(kv[1]), -kv[0]))[1] if multi_groups else content_secs
    peer_total = sum(int(s["chars"]) for s in peer_secs) or 1
    peer_ratios = [int(s["chars"]) / peer_total for s in peer_secs]
    even_spread = (
        len(peer_ratios) >= 4
        and (max(peer_ratios) - min(peer_ratios)) <= 0.08
    )

    signals = {
        "has_recommendation": bool(_RECOMMEND_RE.search(text)),
        "has_demerit_or_risk": bool(_DEMERIT_RE.search(text)),
        "has_deadline": bool(_DEADLINE_RE.search(text)),
        "has_table": bool(_TABLE_RE.search(text)),
        "has_checklist_or_steps": bool(_CHECKLIST_RE.search(text)),
        "heading_count": len(content_secs),
        "peer_section_count": len(peer_secs),
    }

    hints: List[str] = []
    if intro_ratio >= 0.25 and len(text) >= 600:
        hints.append(f"最初の見出し前の導入が全体の {round(intro_ratio * 100)}% を占めています（結論・本題の先出し余地）。")
    if even_spread:
        hints.append(f"同階層の {len(peer_secs)} 節の文字数配分がほぼ均等です（最も重要な論点への重み付け余地）。")
    if len(lengths) >= 8 and sd < 10.0:
        hints.append(f"文長の標準偏差が小さめ（SD={sd}、平均 {avg} 字）で緩急が少ない傾向があります（事実説明＋短い断定考察の緩急余地）。")
    if long_ratio >= 0.25:
        hints.append(f"80 字以上の長文が全体の {round(long_ratio * 100)}% あります（最長 {max_len} 字）。")
    if style in ("proposal", "report", "incident") and not signals["has_recommendation"]:
        hints.append("推奨案や結論の明示が見当たりません（判断を依頼する文書なら推奨案＋デメリット併記の余地）。")
    if style in ("proposal", "report", "notice") and not signals["has_deadline"]:
        hints.append("回答期限や見直し時点の明示が見当たりません（意思決定や対応を求める文書なら期限・見直し時期の追記余地）。")
    if style in ("blog", "article") and len(text) >= 1200 and not signals["has_checklist_or_steps"] and not signals["has_table"]:
        hints.append("表や手順リストが見当たりません（読み手が次に使える要約部品の余地）。")

    return {
        "style": style,
        "intent": intent.strip() or None,
        "char_count": len(text),
        "sections": sections,
        "sentence_stats": {
            "count": len(lengths),
            "avg": avg,
            "median": med,
            "sd": sd,
            "short_ratio_le25": short_ratio,
            "long_ratio_ge80": long_ratio,
            "max": max_len,
        },
        "signals": signals,
        "hints": hints,
    }
