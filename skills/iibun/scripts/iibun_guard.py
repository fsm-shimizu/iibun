#!/usr/bin/env python3
"""iibun v2 差分生成・ハードゲート検証・Soft Warning 検査モジュール。

設計方針:
  - LLM に文字オフセットを計算させない。orig と edited から文・節単位のクリーンな差分を自動生成し、
    notes.json の before/after/reason と柔軟に照合する。
  - ハードゲート（H1_PROTECTED / H2_NUMBERS / H3_MARKDOWN）は明確な破壊・数値消失/捏造・Markdown 破損だけを止める。
    自動カスケード・ロールバックは行わない。
  - Soft Warnings（W_MEANING / W_CONSISTENCY / W_NEW_FIX / W_NUM_FREQ）はブロックも戻しもしない情報提供にとどめる。

標準ライブラリのみで動作する（Python 3.9+）。
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from collections import Counter
from typing import Dict, Iterable, List, Optional, Pattern, Sequence, Set, Tuple

import iibun_markdown as mv

SENTENCE_END = "。！？!?\n"
CLAUSE_END = SENTENCE_END + "、，,"

# ------------------------------------------------------------------ 差分生成と照合

def _derive_ops(orig: str, edited: str) -> List[Dict]:
    res: List[Dict] = []
    sm = difflib.SequenceMatcher(None, orig, edited, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        kind = "insert" if i1 == i2 else ("delete" if j1 == j2 else "replace")
        res.append({
            "kind": kind,
            "orig": {"start": i1, "end": i2},
            "new": {"start": j1, "end": j2},
            "before": orig[i1:i2],
            "after": edited[j1:j2],
        })
    return res


def _draft_diffs(orig: str, edited: str) -> List[Dict]:
    """文字単位の差分を、読みやすい非重複の文・節単位へまとめる。"""
    def ends(t: str) -> bool:
        return any(ch in SENTENCE_END for ch in t)

    out: List[Dict] = []
    for op in _derive_ops(orig, edited):
        op = {
            "orig": dict(op["orig"]),
            "new": dict(op["new"]),
            "before": orig[op["orig"]["start"]:op["orig"]["end"]],
        }
        while (
            op["new"]["start"] == op["new"]["end"]
            and op["orig"]["end"] < len(orig)
            and op["before"][:1] in ("\n", " ")
            and orig[op["orig"]["end"]] == op["before"][0]
        ):
            op["orig"]["start"] += 1
            op["orig"]["end"] += 1
            op["new"]["start"] += 1
            op["new"]["end"] += 1
            op["before"] = orig[op["orig"]["start"]:op["orig"]["end"]]
        if out:
            last = out[-1]
            gap = orig[last["orig"]["end"]:op["orig"]["start"]]
            if (
                not ends(gap)
                and not ends(orig[last["orig"]["start"]:last["orig"]["end"]].rstrip("。！？!?"))
                and not ends(op["before"])
            ):
                last["orig"]["end"], last["new"]["end"] = op["orig"]["end"], op["new"]["end"]
                continue
        out.append({"orig": dict(op["orig"]), "new": dict(op["new"])})

    result: List[Dict] = []
    for k, c in enumerate(out):
        lo = out[k - 1]["orig"]["end"] if k else 0
        hi = out[k + 1]["orig"]["start"] if k + 1 < len(out) else len(orig)
        i1, i2, j1, j2 = c["orig"]["start"], c["orig"]["end"], c["new"]["start"], c["new"]["end"]
        while i1 > lo and orig[i1 - 1] not in CLAUSE_END:
            i1, j1 = i1 - 1, j1 - 1
        while i2 < hi and orig[i2 - 1:i2] not in tuple(CLAUSE_END) and orig[i2] not in "\n":
            i2, j2 = i2 + 1, j2 + 1
        while i1 < i2 and j1 < j2 and orig[i1] == edited[j1] and orig[i1] in CLAUSE_END:
            i1, j1 = i1 + 1, j1 + 1
        same = 0
        while i1 + same < i2 and j1 + same < j2 and orig[i1 + same] == edited[j1 + same]:
            same += 1
        cut = max((idx + 1 for idx in range(same) if orig[i1 + idx] in SENTENCE_END), default=0)
        i1, j1 = i1 + cut, j1 + cut
        before, after = orig[i1:i2], edited[j1:j2]
        if before == after:
            continue
        kind = "insert" if i1 == i2 else ("delete" if j1 == j2 else "replace")
        result.append({
            "kind": kind,
            "orig": {"start": i1, "end": i2},
            "new": {"start": j1, "end": j2},
            "before": before,
            "after": after,
        })
    return result


def _sent_start(text: str, pos: int) -> int:
    j = min(max(pos, 0), len(text))
    while j > 0 and text[j - 1] not in SENTENCE_END:
        j -= 1
    return j


def _sent_end(text: str, pos: int) -> int:
    j = min(max(pos, 0), len(text))
    while j < len(text) and text[j] not in SENTENCE_END:
        j += 1
    return min(j + 1, len(text))


def _sentence_spans(text: str) -> List[Tuple[int, int]]:
    spans: List[Tuple[int, int]] = []
    start = 0
    for i, ch in enumerate(text):
        if ch in SENTENCE_END:
            if text[start:i + 1].strip():
                spans.append((start, i + 1))
            start = i + 1
    if start < len(text) and text[start:].strip():
        spans.append((start, len(text)))
    return spans


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _match_notes(
    orig: str,
    edited: str,
    diffs: List[Dict],
    notes_changes: Optional[Sequence[Dict]],
) -> None:
    """notes.json の changes（before / after / reason）を計算済み差分へ柔軟に紐づける。"""
    if not notes_changes or not diffs:
        return

    diff_ctx: List[Tuple[str, str]] = []
    for d in diffs:
        os_, oe = d["orig"]["start"], d["orig"]["end"]
        ns_, ne = d["new"]["start"], d["new"]["end"]
        o_sent = orig[_sent_start(orig, os_):_sent_end(orig, max(os_, oe - 1))]
        n_sent = edited[_sent_start(edited, ns_):_sent_end(edited, max(ns_, ne - 1))]
        diff_ctx.append((o_sent, n_sent))

    attached_reasons: List[List[str]] = [[] for _ in diffs]
    attached_findings: List[str] = ["" for _ in diffs]

    def _score(note: Dict, idx: int) -> float:
        nb = _norm_ws(note.get("before", ""))
        na = _norm_ws(note.get("after", ""))
        db = _norm_ws(diffs[idx]["before"])
        da = _norm_ws(diffs[idx]["after"])
        o_sent, n_sent = _norm_ws(diff_ctx[idx][0]), _norm_ws(diff_ctx[idx][1])

        if not nb and not na:
            return 0.0
        # 1. 完全一致
        if nb == db and na == da:
            return 100.0
        # 2. 片方または両方の包含一致（diff と note の長さ差を許容）
        b_hit = (not nb and not db) or (nb and db and (nb in db or db in nb))
        a_hit = (not na and not da) or (na and da and (na in da or da in na))
        if b_hit and a_hit:
            return 80.0
        # 3. 所属文単位の包含一致
        b_sent = (not nb) or (nb in o_sent)
        a_sent = (not na) or (na in n_sent)
        if b_sent and a_sent and (nb in o_sent or na in n_sent):
            # 実際に変化した文字列と重なるかを軽く加点
            overlap_bonus = 10.0 if (nb and db and (nb in db or db in nb)) or (na and da and (na in da or da in na)) else 0.0
            return 60.0 + overlap_bonus
        # 4. 類似度フォールバック
        if nb and db:
            rb = difflib.SequenceMatcher(None, nb, db, autojunk=False).ratio()
            ra = difflib.SequenceMatcher(None, na, da, autojunk=False).ratio() if (na and da) else (1.0 if (not na and not da) else 0.3)
            if rb >= 0.65 and ra >= 0.5:
                return 40.0 * (rb + ra) / 2.0
        return 0.0

    for note in notes_changes:
        if not isinstance(note, dict):
            continue
        reason = str(note.get("reason", "")).strip()
        finding = str(note.get("finding", "") or note.get("rule", "")).strip()
        if not reason and not finding:
            continue
        scored = [(idx, _score(note, idx)) for idx in range(len(diffs))]
        best_idx, best_score = max(scored, key=lambda x: x[1])
        if best_score < 35.0:
            continue
        # 複数差分をまたぐ広い note なら同点近い差分にも付与し、通常は最良の 1 件へ付与
        targets = [best_idx]
        if best_score >= 80.0:
            for idx, sc in scored:
                if idx != best_idx and sc >= 80.0 and not attached_reasons[idx]:
                    nb = _norm_ws(note.get("before", ""))
                    db = _norm_ws(diffs[idx]["before"])
                    if nb and db and db in nb and len(nb) > len(db) + 4:
                        targets.append(idx)
        for t in targets:
            if reason and reason not in attached_reasons[t]:
                attached_reasons[t].append(reason)
            if finding and not attached_findings[t]:
                attached_findings[t] = finding

    for idx, d in enumerate(diffs):
        d["reason"] = " ".join(attached_reasons[idx])
        d["finding"] = attached_findings[idx]


def _is_table_chunk(text: str) -> bool:
    """Markdown の表行（| を含む行）で構成された変更片かどうか。"""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return False
    return any(ln.startswith("|") or ln.endswith("|") or ln.count("|") >= 2 for ln in lines)


def _merge_table_diffs(orig: str, edited: str, diffs: List[Dict]) -> List[Dict]:
    """全角スペース表→Markdown表変換など、連続する表行の変更を 1 ブロックにまとめる。"""
    if len(diffs) < 2:
        return diffs
    merged: List[Dict] = []
    for d in diffs:
        if (
            merged
            and _is_table_chunk(merged[-1]["after"])
            and _is_table_chunk(d["after"])
            and orig[merged[-1]["orig"]["end"]:d["orig"]["start"]].strip() == ""
            and edited[merged[-1]["new"]["end"]:d["new"]["start"]].strip() == ""
        ):
            prev = merged[-1]
            prev["orig"]["end"] = d["orig"]["end"]
            prev["new"]["end"] = d["new"]["end"]
            prev["before"] = orig[prev["orig"]["start"]:prev["orig"]["end"]]
            prev["after"] = edited[prev["new"]["start"]:prev["new"]["end"]]
            prev["kind"] = "replace"
        else:
            merged.append(d)
    return merged


def compute_changes(
    orig: str,
    edited: str,
    notes_changes: Optional[Sequence[Dict]] = None,
) -> Dict[str, object]:
    """文・節単位の差分と文単位統計を返す。"""
    diffs = _merge_table_diffs(orig, edited, _draft_diffs(orig, edited))
    for n, d in enumerate(diffs, start=1):
        d["id"] = f"c-{n}"
        d["reason"] = ""
        d["finding"] = ""
    _match_notes(orig, edited, diffs, notes_changes)

    sents = _sentence_spans(orig)
    total_sentences = len(sents)
    changed_idx: Set[int] = set()
    for d in diffs:
        s0, e0 = d["orig"]["start"], d["orig"]["end"]
        for i, (sa, sb) in enumerate(sents):
            if s0 == e0:
                if sa <= s0 <= sb:
                    changed_idx.add(i)
            elif s0 < sb and sa < e0:
                changed_idx.add(i)
    changed_sentences = len(changed_idx)
    if diffs and changed_sentences == 0 and total_sentences > 0:
        changed_sentences = 1
    changed_ratio = round(changed_sentences / total_sentences, 4) if total_sentences else 0.0

    return {
        "changes": diffs,
        "total_sentences": total_sentences,
        "changed_sentences": changed_sentences,
        "changed_ratio": changed_ratio,
    }


# ------------------------------------------------------------------ ハードゲート（H1〜H3）

_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_LIST_NUM_PREFIX = re.compile(r"^(\s*)(\d{1,9}[.)])(?=\s|$)")
_NUM_TOKEN = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?%?")
_TABLE_DELIM = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
_ATX_EMPTY = re.compile(r"^ {0,3}#{1,6}[ \t]*$")
_ATX_NO_SPACE = re.compile(r"^ {0,3}(#{1,6})([^\s#].*)$")


def _clip_bare_url(text: str, start: int, end: int) -> int:
    for i in range(start, end):
        if ord(text[i]) > 127:
            return i
    return end


def _extract_protected_items(text: str, analysis: Dict) -> Dict[str, Counter]:
    fences: Counter = Counter()
    for blk in analysis["blocks"]:
        if blk["kind"] == "code" and blk["lines"]:
            if _FENCE_OPEN_RE.match(blk["lines"][0]["raw"]):
                raw_block = "\n".join(ln["raw"] for ln in blk["lines"])
                fences[raw_block] += 1

    inline_codes: Counter = Counter()
    urls: Counter = Counter()
    for s, e, kind in analysis["protected_spans"]:
        if kind == "inline_code":
            inline_codes[text[s:e]] += 1
        elif kind == "bare_url":
            urls[text[s:_clip_bare_url(text, s, e)]] += 1
        elif kind in ("link_destination", "autolink"):
            urls[text[s:e]] += 1

    return {"fences": fences, "inline_code": inline_codes, "urls": urls}


def _mask_non_prose(text: str, analysis: Dict) -> str:
    """コードブロック・インラインコード・URL を伏せた文字列を作る（H2 数値比較用）。"""
    chars = list(text)
    for s, e, kind in analysis["protected_spans"]:
        if kind == "bare_url":
            e = _clip_bare_url(text, s, e)
        if kind in ("code", "inline_code", "bare_url", "link_destination", "autolink"):
            for i in range(s, min(e, len(chars))):
                if chars[i] != "\n":
                    chars[i] = " "
    return "".join(chars)


def _extract_numbers(text: str, analysis: Dict) -> Tuple[Counter, Counter]:
    """保護区間と Markdown 番号付きリスト先頭（`1. ` 等）を除いて数値トークンを抽出する。

    戻り値: (exact_counter, base_counter)
      exact_counter: カンマ除去・NFKC 正規化済み（例: '62%', '1200', '3.5'）
      base_counter : 末尾 '%' を外した基底数値（例: '62', '1200', '3.5'）
    """
    masked = _mask_non_prose(text, analysis)
    lines = masked.split("\n")
    cleaned_lines: List[str] = []
    for ln in lines:
        m = _LIST_NUM_PREFIX.match(ln)
        if m:
            ln = m.group(1) + (" " * len(m.group(2))) + ln[m.end():]
        cleaned_lines.append(ln)
    norm = unicodedata.normalize("NFKC", "\n".join(cleaned_lines))
    exact: Counter = Counter()
    base: Counter = Counter()
    for m in _NUM_TOKEN.finditer(norm):
        tok = m.group(0).replace(",", "")
        exact[tok] += 1
        base[tok.rstrip("%")] += 1
    return exact, base


def _table_numbers(text: str, analysis: Dict) -> Set[str]:
    """Markdown 表に含まれる基底数値の集合を返す。"""
    vals: Set[str] = set()
    for blk in analysis["blocks"]:
        if blk["kind"] != "table":
            continue
        for ln in blk["lines"]:
            raw = ln["raw"]
            if _TABLE_DELIM.match(raw):
                continue
            norm = unicodedata.normalize("NFKC", raw)
            for m in _NUM_TOKEN.finditer(norm):
                vals.add(m.group(0).replace(",", "").rstrip("%"))
    return vals


def _fence_unclosed_count(text: str) -> int:
    in_fence: Optional[Tuple[str, int]] = None
    for line in text.split("\n"):
        m = _FENCE_OPEN_RE.match(line)
        if in_fence is None:
            if m:
                marker = m.group(1)
                ch, length = marker[0], len(marker)
                # バッククォートの info 文字列に ` が含まれる行はフェンス開始にならない（CommonMark）
                if ch == "`" and "`" in m.group(2):
                    continue
                in_fence = (ch, length)
        else:
            ch, length = in_fence
            if re.match(rf"^ {{0,3}}{re.escape(ch)}{{{length},}}[ \t]*$", line):
                in_fence = None
    return 1 if in_fence is not None else 0


def _corrupted_headings(text: str, analysis: Dict) -> Tuple[Counter, Counter]:
    empty_h: Counter = Counter()
    nospace_h: Counter = Counter()
    code_lines = {
        ln["line"]
        for blk in analysis["blocks"]
        if blk["kind"] in ("code", "frontmatter")
        for ln in blk["lines"]
    }
    for ln in analysis["lines"]:
        if ln["line"] in code_lines:
            continue
        raw = ln["raw"]
        if _ATX_EMPTY.match(raw):
            empty_h[raw.strip()] += 1
        elif _ATX_NO_SPACE.match(raw):
            nospace_h[raw.strip()] += 1
    return empty_h, nospace_h


def check_hard_gates(
    orig: str,
    edited: str,
    fixed_phrases: Iterable[str] = (),
    notes_changes: Optional[Sequence[Dict]] = None,
    orig_findings: Optional[Sequence[Dict]] = None,
) -> Dict[str, List[Dict]]:
    """3 つのハードゲート（H1_PROTECTED / H2_NUMBERS / H3_MARKDOWN）を検査する。

    戻り値: {"hard_errors": [...], "soft_warnings": [...]}
      ※ H2_NUMBERS で数値の出現頻度のみ変わった場合は hard_errors ではなく soft_warnings（W_NUM_FREQ）へ入れる。
    """
    hard_errors: List[Dict] = []
    soft_warnings: List[Dict] = []

    orig_an = mv.analyze_markdown(orig)
    edit_an = mv.analyze_markdown(edited)

    # --- H1_PROTECTED ---
    op = _extract_protected_items(orig, orig_an)
    ep = _extract_protected_items(edited, edit_an)

    for block, cnt in op["fences"].items():
        if ep["fences"][block] < cnt:
            preview = block.split("\n", 1)[0][:40]
            hard_errors.append({
                "code": "H1_PROTECTED",
                "kind": "code_block",
                "detail": f"コードブロック（{preview}…）が変更または削除されています。",
            })
    for code, cnt in op["inline_code"].items():
        if ep["inline_code"][code] < cnt:
            hard_errors.append({
                "code": "H1_PROTECTED",
                "kind": "inline_code",
                "detail": f"インラインコード {code} が変更または削除されています。",
            })
    for url, cnt in op["urls"].items():
        if ep["urls"][url] < cnt:
            hard_errors.append({
                "code": "H1_PROTECTED",
                "kind": "url",
                "detail": f"URL（{url}）が変更または削除されています。",
            })
    for phrase in fixed_phrases:
        if not phrase:
            continue
        oc, ec = orig.count(phrase), edited.count(phrase)
        if oc > 0 and ec < oc:
            hard_errors.append({
                "code": "H1_PROTECTED",
                "kind": "fixed_phrase",
                "detail": f"固定文言「{phrase}」が変更または削除されています（原文 {oc} 件 → 修正後 {ec} 件）。",
            })

    # --- H2_NUMBERS ---
    orig_exact, orig_base = _extract_numbers(orig, orig_an)
    edit_exact, edit_base = _extract_numbers(edited, edit_an)
    edit_table_nums = _table_numbers(edited, edit_an)

    # 1. 完全消失チェック
    for num, oc in sorted(orig_base.items()):
        ec = edit_base.get(num, 0)
        if ec == 0:
            hard_errors.append({
                "code": "H2_NUMBERS",
                "kind": "missing_number",
                "value": num,
                "detail": f"原文の数値「{num}」が文書全体から完全に消えています。",
            })
        elif ec != oc:
            soft_warnings.append({
                "code": "W_NUM_FREQ",
                "value": num,
                "detail": f"数値「{num}」の出現回数が変わりました（原文 {oc} 回 → 修正後 {ec} 回）。重複整理による圧縮であれば問題ありません。",
                "explained": False,
            })

    # 2. 捏造（新規数値出現）チェック
    for num, ec in sorted(edit_base.items()):
        if orig_base.get(num, 0) == 0:
            hard_errors.append({
                "code": "H2_NUMBERS",
                "kind": "fabricated_number",
                "value": num,
                "detail": f"原文にない数値「{num}」が新たに追加されています。",
            })

    # 3. パーセント記号の消失チェック（表に基底値がある P-05 削除は除外）
    for tok, oc in sorted(orig_exact.items()):
        if not tok.endswith("%"):
            continue
        ec = edit_exact.get(tok, 0)
        base_num = tok[:-1]
        if ec == 0 and edit_base.get(base_num, 0) > 0 and base_num not in edit_table_nums:
            hard_errors.append({
                "code": "H2_NUMBERS",
                "kind": "lost_percent",
                "value": tok,
                "detail": f"割合表記「{tok}」の % が失われています。",
            })

    # --- H3_MARKDOWN ---
    orig_unclosed = _fence_unclosed_count(orig)
    edit_unclosed = _fence_unclosed_count(edited)
    if edit_unclosed > orig_unclosed:
        hard_errors.append({
            "code": "H3_MARKDOWN",
            "kind": "unbalanced_fence",
            "detail": "コードフェンス（``` または ~~~）の開閉が対応していません。",
        })

    o_empty_h, o_nospace_h = _corrupted_headings(orig, orig_an)
    e_empty_h, e_nospace_h = _corrupted_headings(edited, edit_an)
    for h, cnt in e_empty_h.items():
        if cnt > o_empty_h.get(h, 0):
            hard_errors.append({
                "code": "H3_MARKDOWN",
                "kind": "empty_heading",
                "detail": f"見出し記号だけの空の見出し（{h}）が生じています。",
            })
    for h, cnt in e_nospace_h.items():
        if cnt > o_nospace_h.get(h, 0):
            hard_errors.append({
                "code": "H3_MARKDOWN",
                "kind": "malformed_heading",
                "detail": f"見出し記号の後ろに空白がない行（{h[:30]}）が生じています。",
            })

    return {"hard_errors": hard_errors, "soft_warnings": soft_warnings}


# ------------------------------------------------------------------ Soft Warnings（W_MEANING / W_CONSISTENCY / W_NEW_FIX）

# v1 の「少なくなります」誤爆バグを修正: (?!な) → (?!ない|なかっ)
_NOT_ONLY = re.compile(
    r"だけ(?:で|では)なく|いただけ|ませんか(?=[。？?\n]|$)"
    r"|(?:つな|少な|危な|おこな|行な|きたな|汚な|はかな|切な)(?:い|く|かっ)(?!ない|なかっ)"
)
_NEGATION = re.compile(r"ません|ない|無い|対象外|なかっ|無かっ|なく|無く")
_CONDITION_WORDS = ("必ず", "のみ", "だけ", "まで", "以上", "以下", "未満", "すべて", "いずれ", "原則")

_MODALITY_PATTERNS: Dict[str, Pattern] = {
    "問い": re.compile(r"[？?]|(?:か|かね|かな)[。」』）)\s]*$"),
    "依頼": re.compile(
        r"ください|下さい|てほしい|でほしい|お願い|願います|ていただけ|でいただけ|てもらえ|でもらえ|いただきたい"
    ),
    "勧め": re.compile(
        r"ましょう|ませんか|ほうがよい|ほうがいい|方がよい|方がいい|とよい|といい|おすすめ|お勧め|お薦め|べき|推奨|望ましい|望ましく"
    ),
    "決まり": re.compile(
        r"なければなりません|なければならない|なくてはならない|なくてはいけない|ねばならない|"
        r"必要があ|必要です|必須|てはいけ|ではいけ|てはなら|ではなら|禁止|ものとします|ものとする|こととします|ことになっています|義務"
    ),
    "許可": re.compile(
        r"てもよい|でもよい|てもいい|でもいい|ても構わ|でも構わ|てもかまわ|でもかまわ|て差し支え|で差し支え|許可"
    ),
    "推量": re.compile(
        r"でしょう|だろう|であろう|かもしれ|と思われ|と考えられ|おそらく|恐らく|たぶん|多分|ようです|ようだ|みたい|はず(?![さしすせそれ])"
    ),
    "伝聞": re.compile(
        r"そうです|そうだ|とのこと|らしい|と言われ|といわれ|とされ|によると|によれば|"
        r"と(?:いう|いいます|言います|聞きます|聞いています)[。」』）)\s]*$"
    ),
    "確度": re.compile(
        r"絶対に|確実に|間違いなく|きっと|ほぼ|ほとんど|約(?=[ \u3000]?[0-9０-９一二三四五六七八九十百千万])|"
        r"およそ|おおよそ|大体|だいたい|おおむね|たいてい|通常|一般に|一般的に|場合があ|ことがあ|こともあ|可能性|恐れがあ|おそれがあ|程度"
    ),
}


def _strip_bold(text: str) -> str:
    return text.replace("**", "").replace("__", "")


def _split_sents(text: str) -> List[str]:
    out, start = [], 0
    for i, ch in enumerate(text):
        if ch in SENTENCE_END:
            s = text[start:i + 1].strip()
            if s:
                out.append(s)
            start = i + 1
    if start < len(text) and text[start:].strip():
        out.append(text[start:].strip())
    return out


def _meaning_counts(text: str) -> Dict[str, Counter]:
    cleaned = _strip_bold(text)
    res: Dict[str, Counter] = {"否定": Counter(), "条件": Counter()}
    for k in _MODALITY_PATTERNS:
        res[k] = Counter()

    for s in _split_sents(cleaned):
        norm = unicodedata.normalize("NFKC", s)
        excl = [(m.start(), m.end()) for m in _NOT_ONLY.finditer(norm)]

        def _excluded(a: int, b: int) -> bool:
            return any(x <= a and b <= y for x, y in excl)

        for m in _NEGATION.finditer(norm):
            if not _excluded(m.start(), m.end()):
                res["否定"][m.group(0)] += 1

        for w in _CONDITION_WORDS:
            for m in re.finditer(re.escape(w), norm):
                if w == "だけ" and _excluded(m.start(), m.end()):
                    continue
                res["条件"][w] += 1

        for k, pat in _MODALITY_PATTERNS.items():
            for m in pat.finditer(norm):
                res[k][m.group(0)] += 1

    return res


def _fmt_counter(c: Counter) -> str:
    return "・".join(f"「{k}」{n}" for k, n in sorted(c.items())) or "なし"


def _group_sentence_regions(orig: str, edited: str, changes: Sequence[Dict]) -> List[Tuple[List[Dict], str, str]]:
    """同じ原文の文に触れる変更をグループ化し、前後で比較する文領域を返す。"""
    if not changes:
        return []
    ordered = sorted(changes, key=lambda c: c["orig"]["start"])
    groups: List[List[Dict]] = []
    cur_end = -1
    for ch in ordered:
        os_ = _sent_start(orig, ch["orig"]["start"])
        oe_ = _sent_end(orig, max(ch["orig"]["start"], ch["orig"]["end"] - 1))
        if groups and os_ < cur_end:
            groups[-1].append(ch)
            cur_end = max(cur_end, oe_)
        else:
            groups.append([ch])
            cur_end = oe_

    out: List[Tuple[List[Dict], str, str]] = []
    for g in groups:
        os_ = min(_sent_start(orig, c["orig"]["start"]) for c in g)
        oe_ = max(_sent_end(orig, max(c["orig"]["start"], c["orig"]["end"] - 1)) for c in g)
        a = g[0]["orig"]["start"]
        b = g[-1]["orig"]["end"]
        c_ = g[0]["new"]["start"]
        d_ = g[-1]["new"]["end"]
        head, tail = orig[os_:a], orig[b:oe_]
        if c_ >= len(head) and edited[c_ - len(head):c_] == head and edited[d_:d_ + len(tail)] == tail:
            after_region = edited[c_ - len(head):d_ + len(tail)]
        elif d_ == c_ and (c_ == 0 or edited[c_ - 1] in SENTENCE_END) and a == os_ and b == oe_:
            after_region = ""
        else:
            ns_ = _sent_start(edited, c_)
            ne_ = _sent_end(edited, max(c_, d_ - 1))
            after_region = edited[ns_:ne_]
        out.append((g, orig[os_:oe_], after_region))
    return out


_BOLD_LABEL_ITEM = re.compile(r"^\s*(?:[-+*]|\d{1,9}[.)])\s+\*\*[^*\n]{1,30}\*\*(?:\s*[：:])?")


def _count_visible_term(text: str, analysis: Dict, form: str) -> int:
    vis = _mask_non_prose(text, analysis)
    alnum = re.fullmatch(r"[A-Za-z0-9]+", form) is not None
    cnt, pos = 0, vis.find(form)
    while pos != -1:
        end = pos + len(form)
        ok = True
        if alnum:
            ok = not (pos > 0 and vis[pos - 1].isascii() and vis[pos - 1].isalnum()) and not (
                end < len(vis) and vis[end].isascii() and vis[end].isalnum()
            )
        if ok:
            cnt += 1
        pos = vis.find(form, pos + 1)
    return cnt


def check_soft_warnings(
    orig: str,
    edited: str,
    changes: Sequence[Dict],
    orig_findings: Optional[Sequence[Dict]] = None,
    new_findings: Optional[Sequence[Dict]] = None,
    dict_rows: Optional[Sequence[Dict]] = None,
) -> List[Dict]:
    """Soft Warnings（W_MEANING / W_CONSISTENCY / W_NEW_FIX）を収集する。ブロックも戻しもしない。"""
    warnings: List[Dict] = []

    # --- 1. W_MEANING ---
    for group, before_reg, after_reg in _group_sentence_regions(orig, edited, changes):
        cb = _meaning_counts(before_reg)
        ca = _meaning_counts(after_reg)
        explained = all(bool(str(ch.get("reason", "")).strip()) for ch in group)
        cids = ",".join(str(ch.get("id", "")) for ch in group)
        for cat in cb:
            if sum(cb[cat].values()) != sum(ca[cat].values()):
                warnings.append({
                    "code": "W_MEANING",
                    "change_id": cids,
                    "category": cat,
                    "detail": f"{cids}: {cat}の語数が変化しました（前: {_fmt_counter(cb[cat])} → 後: {_fmt_counter(ca[cat])}）。",
                    "explained": explained,
                })

    # --- 2. W_CONSISTENCY ---
    orig_an = mv.analyze_markdown(orig)
    edit_an = mv.analyze_markdown(edited)

    # 2a. normalized 辞書語の一部だけ修正して他に残したケース
    seen_forms: Set[str] = set()
    for row in dict_rows or []:
        if row.get("status", "active") != "active" or row.get("value") != "normalized":
            continue
        for form in [f.strip() for f in str(row.get("term", "")).split("／") if f.strip()]:
            if form in seen_forms:
                continue
            seen_forms.add(form)
            oc = _count_visible_term(orig, orig_an, form)
            if oc < 2:
                continue
            ec = _count_visible_term(edited, edit_an, form)
            if 0 < ec < oc:
                warnings.append({
                    "code": "W_CONSISTENCY",
                    "kind": "dict_partial",
                    "term": form,
                    "detail": f"表記「{form}」を {oc - ec} 箇所直しましたが、本文内にまだ {ec} 箇所残っています。",
                    "explained": False,
                })

    # 2b. P-07 太字ラベル箇条書きの部分残し
    orig_bold_items = sum(1 for ln in orig.split("\n") if _BOLD_LABEL_ITEM.match(ln))
    edit_bold_items = sum(1 for ln in edited.split("\n") if _BOLD_LABEL_ITEM.match(ln))
    if orig_bold_items >= 2 and 0 < edit_bold_items < orig_bold_items:
        warnings.append({
            "code": "W_CONSISTENCY",
            "kind": "bold_label_partial",
            "detail": f"箇条書きの太字ラベルを一部（{orig_bold_items - edit_bold_items} 件）外しましたが、{edit_bold_items} 件残っています。",
            "explained": False,
        })

    # --- 3. W_NEW_FIX ---
    if new_findings is not None:
        orig_fix_counts: Counter = Counter(
            (f.get("rule", ""), f.get("text", ""))
            for f in (orig_findings or [])
            if f.get("level") == "要修正" and f.get("action") == "fix"
        )
        new_fix_counts: Counter = Counter()
        for f in new_findings:
            if f.get("level") == "要修正" and f.get("action") == "fix":
                key = (f.get("rule", ""), f.get("text", ""))
                new_fix_counts[key] += 1
                if new_fix_counts[key] > orig_fix_counts[key]:
                    warnings.append({
                        "code": "W_NEW_FIX",
                        "rule": f.get("rule", ""),
                        "line": f.get("line", 0),
                        "text": f.get("text", ""),
                        "detail": f"L{f.get('line', 0)}: 修正後に新たな要修正箇所「{f.get('text', '')}」が生じました（{f.get('note', '')}）。",
                        "explained": False,
                    })

    return warnings
