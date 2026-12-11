#!/usr/bin/env python3
"""iibun v2.2 文書種別プロファイル × 7 軸トレイト合成・動的指示コンパイラ（標準ライブラリのみ）。

役割:
  1. 24 プリセット文書種別（rules/styles/<type>.md）およびユーザー拡張（iibun-local/styles/<name>.md）の
     YAML-subset フロントマターを読み込む。
  2. 7 軸属性（tone / domain / goal / format / audience / voice / rigor）のトレイト規則と
     種別固有の抜き差し指定・CLI の --attr 上書きを合成する。
  3. 4 層（機械検出・同梱辞書・LLM 判断原則・--advise 編集提案レンズ）の有効集合を解決する。
  4. OUT/_work/active_rules.md（および --advise 時の active_advise.md）を動的生成する。
  5. 24 種別の自動スタイル推定（detect_style）を行う。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

ALL_STYLES: Tuple[str, ...] = (
    # 汎用
    "general",
    # 発信・マーケ・広報 (7)
    "blog",
    "article",
    "sns",
    "mail-magazine",
    "promo",
    "press-release",
    "interview",
    # 業務・意思決定・連絡 (7)
    "proposal",
    "report",
    "incident",
    "notice",
    "minutes",
    "mail",
    "slides",
    # 実務・技術・採用 (4)
    "manual",
    "spec",
    "pr",
    "career",
    # 厳密・学術 (2)
    "formal",
    "paper",
    # 表現・創作・音声 (3)
    "essay",
    "novel",
    "script",
)

STYLE_ALIASES: Dict[str, str] = {
    "newsletter": "mail-magazine",
    "mag": "mail-magazine",
    "tech": "article",
    "tech-article": "article",
    "x": "sns",
    "twitter": "sns",
    "linkedin": "sns",
    "lp": "promo",
    "sales": "promo",
    "pr-release": "press-release",
    "release": "press-release",
    "case-study": "interview",
    "dialogue": "interview",
    "ringi": "proposal",
    "business-report": "report",
    "postmortem": "incident",
    "announcement": "notice",
    "apology": "notice",
    "chat": "mail",
    "email": "mail",
    "slack": "mail",
    "minute": "minutes",
    "slide": "slides",
    "deck": "slides",
    "presentation": "slides",
    "faq": "manual",
    "help": "manual",
    "howto": "manual",
    "readme": "manual",
    "prd": "spec",
    "rfc": "spec",
    "adr": "spec",
    "dev": "spec",
    "changelog": "pr",
    "release-notes": "pr",
    "job": "career",
    "resume": "career",
    "recruiting": "career",
    "contract": "formal",
    "legal": "formal",
    "regulation": "formal",
    "policy": "formal",
    "academic": "paper",
    "academic-report": "paper",
    "column": "essay",
    "fiction": "novel",
    "story": "novel",
    "speech": "script",
    "video-script": "script",
    "podcast": "script",
}

AXIS_VALUES: Dict[str, Tuple[str, ...]] = {
    "tone": ("formal", "neutral", "casual"),
    "domain": ("tech", "business", "academic", "general", "creative"),
    "goal": ("inform", "decide", "persuade", "record", "instruct", "express"),
    "format": ("prose", "slides", "message", "short", "structured", "dialogue"),
    "audience": ("internal", "external", "public"),
    "voice": ("personal", "institutional", "hybrid", "character"),
    "rigor": ("strict", "standard", "expressive"),
}

DEFAULT_ATTRS: Dict[str, str] = {
    "tone": "neutral",
    "domain": "general",
    "goal": "inform",
    "format": "prose",
    "audience": "public",
    "voice": "institutional",
    "rigor": "standard",
}

# どの文書種別・属性上書きでも絶対に外さない安全核
CORE_PROTECTED_DETECT: Set[str] = {"W-07", "W-08", "M-01", "M-08"}
CORE_PROTECTED_JUDGMENT: Set[str] = {"J-08", "J-10", "J-11", "J-12"}

# 同梱 ng.tsv（全 56 行）のタグ分類（テストで全行カバーを機械保証する）
BUNDLED_DICT_TAGS: Dict[str, Tuple[str, ...]] = {
    "hard_error": (
        "ng-0055", "ng-0056", "ng-0057",  # 二重敬語
        "ng-0058", "ng-0059", "ng-0060", "ng-0061", "ng-0062",  # 重複表現
        "ng-0063", "ng-0064", "ng-0065",
        "ng-0066", "ng-0067", "ng-0090", "ng-0091",  # 誤用
        "ng-0068", "ng-0069",  # 表記の誤り
        "ng-0088", "ng-0089",  # 誤用敬語・謙譲尊敬混用
    ),
    "colloquial_error": (
        "ng-0049", "ng-0050", "ng-0051",  # ら抜き
        "ng-0052", "ng-0053", "ng-0054",  # さ入れ
    ),
    "kanji_open": (
        "ng-0018", "ng-0019", "ng-0020", "ng-0021", "ng-0022",
        "ng-0023", "ng-0025", "ng-0026", "ng-0038",
    ),
    "stiff_legal": (
        "ng-0008", "ng-0009", "ng-0016", "ng-0070",
    ),
    "hedging": (
        "ng-0001", "ng-0002", "ng-0004", "ng-0078",
    ),
    "politeness_close": (
        "ng-0013",
    ),
    "ai_slop": (
        "ng-0003", "ng-0005", "ng-0006", "ng-0007", "ng-0010", "ng-0011",
        "ng-0012", "ng-0014", "ng-0015", "ng-0017",
        "ng-0071", "ng-0072", "ng-0073", "ng-0074", "ng-0075", "ng-0076", "ng-0077",
        "ng-0079", "ng-0080", "ng-0081", "ng-0082", "ng-0083", "ng-0084", "ng-0085", "ng-0086", "ng-0087",
        "ng-0092", "ng-0093", "ng-0094", "ng-0095", "ng-0096", "ng-0097",
    ),
}

# 7 軸トレイト由来のデフォルト抜き差し規則
TRAIT_RULES: Dict[Tuple[str, str], Dict[str, Tuple[str, ...]]] = {
    ("tone", "formal"): {
        "dict_off_tags": ("stiff_legal",),
        "judgment_focus": ("J-02",),
    },
    ("domain", "tech"): {
        "judgment_off": ("J-16",),
        "judgment_focus": ("J-13",),
    },
    ("domain", "academic"): {
        "detect_off": ("L-02",),
        "judgment_off": ("J-16",),
    },
    ("domain", "creative"): {
        "judgment_off": ("J-16",),
    },
    ("goal", "decide"): {
        "advise_lenses": ("decision_completeness", "weight_order", "failure_verb"),
    },
    ("goal", "persuade"): {
        "advise_lenses": ("value_cta", "headline_fit", "failure_verb"),
    },
    ("goal", "instruct"): {
        "judgment_focus": ("J-09",),
        "advise_lenses": ("step_clarity", "failure_verb"),
    },
    ("goal", "inform"): {
        "advise_lenses": ("kimi_rhythm", "reusable_parts", "weight_order"),
    },
    ("goal", "record"): {
        "advise_lenses": ("fact_gap",),
    },
    ("goal", "express"): {
        "advise_lenses": ("cognitive_rhythm",),
    },
    ("format", "slides"): {
        "detect_off": ("P-01", "P-02", "P-07", "M-05"),
        "detect_on": ("M-12",),
        "judgment_off": ("J-04", "J-06", "J-15"),
        "advise_lenses": ("slide_density",),
    },
    ("format", "message"): {
        "detect_off": ("P-03",),
        "dict_off_tags": ("politeness_close",),
        "judgment_off": ("J-04",),
        "advise_lenses": ("request_clarity",),
    },
    ("format", "short"): {
        "detect_off": ("M-05", "M-06", "P-02", "P-03"),
        "judgment_off": ("J-01", "J-04", "J-06", "J-17"),
        "advise_lenses": ("hook_clarity",),
    },
    ("format", "structured"): {
        "detect_off": ("P-07",),
        "judgment_off": ("J-04",),
    },
    ("format", "dialogue"): {
        "detect_off": ("M-05", "M-07", "M-03", "P-03"),
        "detect_on": ("M-13",),
        "judgment_off": ("J-01", "J-02", "J-04", "J-06", "J-13", "J-14", "J-17"),
        "advise_lenses": ("spoken_flow",),
    },
    ("audience", "external"): {
        "judgment_focus": ("J-02", "J-03"),
    },
    ("audience", "public"): {
        "judgment_focus": ("J-03", "J-12"),
    },
    ("voice", "institutional"): {
        "judgment_focus": ("J-03",),
    },
    ("voice", "hybrid"): {
        "judgment_focus": ("J-08",),
    },
    ("voice", "character"): {
        "detect_off": ("M-07", "M-03", "S-04", "W-11"),
        "dict_off_tags": ("ai_slop", "colloquial_error"),
        "judgment_off": ("J-02", "J-03", "J-05", "J-13", "J-14", "J-16", "J-17"),
    },
    ("rigor", "strict"): {
        "detect_off": ("M-03", "L-02"),
        "dict_off_tags": ("kanji_open",),
        "judgment_off": ("J-07", "J-15"),
        "judgment_focus": ("J-09", "J-12"),
        "advise_lenses": ("ambiguity_gap",),
    },
    ("rigor", "expressive"): {
        "detect_off": ("M-06", "M-07", "S-04"),
        "judgment_off": ("J-01", "J-06", "J-13", "J-17"),
    },
}

_STYLE_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")


def normalize_style_name(name: str) -> str:
    raw = (name or "").strip().lower()
    return STYLE_ALIASES.get(raw, raw)


def parse_attr_overrides(raw_specs: Sequence[str]) -> Dict[str, str]:
    """CLI の --attr key=value[,key2=value2] を検証して辞書へ変換する。"""
    out: Dict[str, str] = {}
    for spec in raw_specs or ():
        for part in str(spec).split(","):
            item = part.strip()
            if not item:
                continue
            if "=" not in item:
                raise ValueError(f"--attr は key=value 形式で指定してください: {item}")
            k, v = item.split("=", 1)
            k = k.strip().lower()
            v = v.strip().lower()
            if k not in AXIS_VALUES:
                raise ValueError(f"未知の属性軸です: {k}（利用可能: {', '.join(AXIS_VALUES.keys())}）")
            if v not in AXIS_VALUES[k]:
                raise ValueError(f"属性 {k} の値が不正です: {v}（利用可能: {', '.join(AXIS_VALUES[k])}）")
            out[k] = v
    return out


def _parse_inline_list(val: str) -> List[str]:
    s = val.strip()
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [x.strip().strip("\"'") for x in inner.split(",") if x.strip()]
    if not s or s in ("none", "なし", "[]"):
        return []
    return [s.strip("\"'")]


def parse_style_file(path: Path) -> Dict[str, object]:
    """rules/styles/<name>.md のフロントマターと本文を標準ライブラリのみで解析する。"""
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    meta: Dict[str, object] = {
        "id": path.stem,
        "label": path.stem,
        "attrs": dict(DEFAULT_ATTRS),
        "detect_off": [],
        "detect_keep": [],
        "detect_on": [],
        "dict_off_tags": [],
        "dict_off_ids": [],
        "dict_keep_ids": [],
        "judgment_off": [],
        "judgment_keep": [],
        "judgment_focus": [],
        "advise_lenses": [],
    }
    body = text
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if m:
        fm, body = m.group(1), m.group(2).lstrip("\n")
        in_attrs = False
        for raw_ln in fm.split("\n"):
            ln = raw_ln.split("#", 1)[0].rstrip()
            if not ln.strip():
                continue
            if in_attrs and (raw_ln.startswith("  ") or raw_ln.startswith("\t")):
                if ":" in ln:
                    ak, av = ln.strip().split(":", 1)
                    ak, av = ak.strip(), av.strip().strip("\"'")
                    if ak in AXIS_VALUES and av in AXIS_VALUES[ak]:
                        meta["attrs"][ak] = av  # type: ignore[index]
                continue
            in_attrs = False
            if ":" not in ln:
                continue
            k, v = ln.split(":", 1)
            k, v = k.strip(), v.strip()
            if k == "attrs":
                in_attrs = True
            elif k in ("id", "label"):
                meta[k] = v.strip("\"'")
            elif k in (
                "detect_off", "detect_keep", "detect_on",
                "dict_off_tags", "dict_off_ids", "dict_keep_ids",
                "judgment_off", "judgment_keep", "judgment_focus",
                "advise_lenses", "aliases",
            ):
                meta[k] = _parse_inline_list(v)
    else:
        # 後方互換: フロントマターのない旧形式でも「## 外す規則」を読む
        sec = None
        for ln in text.split("\n"):
            if ln.startswith("## "):
                sec = ln[3:].strip()
            elif sec == "外す規則" and ln.startswith("- "):
                rm = re.match(r"^([A-Z]-\d+)", ln[2:].strip())
                if rm:
                    meta["detect_off"].append(rm.group(1))  # type: ignore[union-attr]
    meta["body"] = body.strip()
    meta["path"] = str(path)
    return meta


def find_style_path(skill_dir: Path, name: str, local_dir: Optional[Path] = None) -> Path:
    """iibun-local/styles/<name>.md を優先し、なければ内蔵 rules/styles/<name>.md を返す。"""
    norm = normalize_style_name(name)
    if not _STYLE_NAME_RE.match(norm):
        raise ValueError(f"スタイル名が不正です: {name}")
    if local_dir is not None:
        custom = Path(local_dir) / "styles" / f"{norm}.md"
        if custom.is_file():
            return custom
    builtin = Path(skill_dir) / "rules" / "styles" / f"{norm}.md"
    if builtin.is_file():
        return builtin
    raise ValueError(
        f"スタイル「{name}」が見つかりません。利用可能: {', '.join(ALL_STYLES)}"
    )


def resolve_profile(
    skill_dir: Path,
    style_name: str,
    attr_overrides: Optional[Dict[str, str]] = None,
    local_dir: Optional[Path] = None,
) -> Dict[str, object]:
    """種別プロファイル＋7 軸トレイト＋--attr 上書きを合成し、4 層の最終設定を返す。"""
    path = find_style_path(skill_dir, style_name, local_dir=local_dir)
    raw = parse_style_file(path)

    attrs: Dict[str, str] = dict(DEFAULT_ATTRS)
    attrs.update(raw.get("attrs") or {})  # type: ignore[arg-type]
    overrides = dict(attr_overrides or {})
    for k, v in overrides.items():
        if k not in AXIS_VALUES or v not in AXIS_VALUES[k]:
            raise ValueError(f"属性上書きが不正です: {k}={v}")
        attrs[k] = v

    detect_off: Set[str] = set()
    detect_on: Set[str] = set()
    dict_off_tags: Set[str] = set()
    dict_off_ids: Set[str] = set()
    judgment_off: Set[str] = set()
    judgment_focus: List[str] = []
    trait_lenses: List[str] = []

    def _add_unique(dst: List[str], items: Iterable[str]) -> None:
        for it in items:
            if it and it not in dst:
                dst.append(it)

    # 1. 7 軸トレイト由来のベース設定を集約
    for axis, val in attrs.items():
        tr = TRAIT_RULES.get((axis, val))
        if not tr:
            continue
        detect_off.update(tr.get("detect_off", ()))
        detect_on.update(tr.get("detect_on", ()))
        dict_off_tags.update(tr.get("dict_off_tags", ()))
        judgment_off.update(tr.get("judgment_off", ()))
        _add_unique(judgment_focus, tr.get("judgment_focus", ()))
        _add_unique(trait_lenses, tr.get("advise_lenses", ()))

    # 2. 種別プロファイル固有の抜き差しを適用
    detect_off.update(raw.get("detect_off") or ())  # type: ignore[arg-type]
    detect_off.difference_update(raw.get("detect_keep") or ())  # type: ignore[arg-type]
    detect_on.update(raw.get("detect_on") or ())  # type: ignore[arg-type]
    detect_off.difference_update(detect_on)

    dict_off_tags.update(raw.get("dict_off_tags") or ())  # type: ignore[arg-type]
    for tag in dict_off_tags:
        dict_off_ids.update(BUNDLED_DICT_TAGS.get(tag, ()))
    dict_off_ids.update(raw.get("dict_off_ids") or ())  # type: ignore[arg-type]
    dict_off_ids.difference_update(raw.get("dict_keep_ids") or ())  # type: ignore[arg-type]

    judgment_off.update(raw.get("judgment_off") or ())  # type: ignore[arg-type]
    judgment_off.difference_update(raw.get("judgment_keep") or ())  # type: ignore[arg-type]

    # 3. どの種別・上書きでも安全核は絶対に外さない
    detect_off.difference_update(CORE_PROTECTED_DETECT)
    judgment_off.difference_update(CORE_PROTECTED_JUDGMENT)

    # 重点リスト（OFF になった原則は除外）
    final_focus: List[str] = []
    _add_unique(final_focus, raw.get("judgment_focus") or ())  # type: ignore[arg-type]
    _add_unique(final_focus, judgment_focus)
    final_focus = [j for j in final_focus if j not in judgment_off]

    # 4. --advise レンズ（edge は常に先頭。明示指定があればそれを優先し、--attr 上書き由来のレンズも追加）
    lenses: List[str] = ["edge"]
    explicit_lenses = list(raw.get("advise_lenses") or ())  # type: ignore[arg-type]
    if explicit_lenses:
        _add_unique(lenses, explicit_lenses)
        # --attr で上書きされた軸に紐づくレンズがあれば追加
        for k, v in overrides.items():
            tr = TRAIT_RULES.get((k, v))
            if tr:
                _add_unique(lenses, tr.get("advise_lenses", ()))
    else:
        _add_unique(lenses, trait_lenses)
    if len(lenses) == 1:
        _add_unique(lenses, ("weight_order", "kimi_rhythm", "failure_verb"))
    lenses = lenses[:5]

    return {
        "style": str(raw["id"]),
        "label": str(raw["label"]),
        "attrs": attrs,
        "attr_overrides": overrides,
        "detect_off": sorted(detect_off),
        "detect_on": sorted(detect_on),
        "dict_off_tags": sorted(dict_off_tags),
        "dict_off_ids": sorted(dict_off_ids),
        "judgment_off": sorted(judgment_off),
        "judgment_focus": final_focus,
        "advise_lenses": lenses,
        "body": str(raw["body"]),
        "source_path": str(path),
    }


# ------------------------------------------------------------------ 動的指示コンパイラ

_J_BLOCK_RE = re.compile(r"(?=^### (J-\d+)｜)", re.M)


def compile_active_rules(
    profile: Dict[str, object],
    keep_md: str,
    judgment_md: str,
    intent: str = "",
) -> str:
    """この文書専用の推敲ルールパック（OUT/_work/active_rules.md）を合成する。"""
    style = str(profile["style"])
    label = str(profile["label"])
    attrs: Dict[str, str] = profile["attrs"]  # type: ignore[assignment]
    overrides: Dict[str, str] = profile.get("attr_overrides") or {}  # type: ignore[assignment]
    j_off: Set[str] = set(profile.get("judgment_off") or ())  # type: ignore[arg-type]
    j_focus: Set[str] = set(profile.get("judgment_focus") or ())  # type: ignore[arg-type]
    d_off: List[str] = list(profile.get("detect_off") or ())  # type: ignore[arg-type]
    d_on: List[str] = list(profile.get("detect_on") or ())  # type: ignore[arg-type]

    attr_line = " / ".join(
        f"{k}={v}" + ("*" if k in overrides else "") for k, v in attrs.items()
    )
    meta_lines = [
        f"# 適用ルールパック（{style}｜{label}）",
        "",
        f"- 属性: {attr_line}",
    ]
    if intent:
        meta_lines.append(f"- 利用者の意図・読者メモ: {intent}")
    if d_off:
        meta_lines.append(f"- 自動停止した機械検出: {', '.join(d_off)}")
    if d_on:
        meta_lines.append(f"- 追加起動した専用検出: {', '.join(d_on)}")
    if j_off:
        meta_lines.append(f"- この種別で除外した判断原則: {', '.join(sorted(j_off))}（下のリストから除去済み）")

    # judgment.md から j_off を物理的に除去し、j_focus へ【重点】マークを付与
    parts = _J_BLOCK_RE.split(judgment_md.strip())
    kept_blocks: List[str] = []
    active_count = 0
    for block in parts:
        bm = re.match(r"^### (J-\d+)｜", block)
        if not bm:
            continue
        jid = bm.group(1)
        if jid in j_off:
            continue
        active_count += 1
        if jid in j_focus:
            block = re.sub(r"^(### J-\d+｜)", r"\1【重点】", block, count=1)
        kept_blocks.append(block.strip())

    sections = [
        "\n".join(meta_lines),
        "---",
        keep_md.strip(),
        "---",
        f"## 文書種別ガイド（{style}｜{label}）",
        str(profile.get("body", "")).strip(),
        "---",
        f"## 適用する LLM 判断原則（全 {active_count} 本・不要原則は除去済み）",
        "以下に載っている原則だけを適用する。該当しない文やすでに自然な文は触らない。",
        "\n\n".join(kept_blocks),
        "",
    ]
    return "\n\n".join(s for s in sections if s is not None)


_LENS_SPLIT_RE = re.compile(r"(?=^### \[([a-z0-9_]+)\])", re.M)


def compile_active_advise(
    profile: Dict[str, object],
    advise_md: str,
    intent: str = "",
) -> str:
    """--advise 用に該当種別の編集提案レンズだけを抜き出した active_advise.md を合成する。"""
    style = str(profile["style"])
    label = str(profile["label"])
    want_lenses: List[str] = list(profile.get("advise_lenses") or ["edge"])  # type: ignore[arg-type]

    # advise.md は `<!-- LENSES_START -->` と `<!-- LENSES_END -->` でモジュール区間を区切る
    start_marker = "<!-- LENSES_START -->"
    end_marker = "<!-- LENSES_END -->"
    if start_marker not in advise_md or end_marker not in advise_md:
        return advise_md

    head, rest = advise_md.split(start_marker, 1)
    lens_zone, tail = rest.split(end_marker, 1)

    lens_map: Dict[str, str] = {}
    for chunk in _LENS_SPLIT_RE.split(lens_zone.strip()):
        lm = re.match(r"^### \[([a-z0-9_]+)\]\s*(.*)$", chunk.strip(), re.S)
        if lm:
            lens_id = lm.group(1)
            # 内部タグ [lens_id] を外して見やすい見出しへ整形
            lens_map[lens_id] = "### " + lm.group(2).strip()

    chosen: List[str] = []
    for lid in want_lenses:
        if lid in lens_map:
            chosen.append(lens_map[lid])

    header_note = f"> 適用スタイル: **{style}（{label}）**｜選択レンズ: {', '.join(want_lenses)}"
    if intent:
        header_note += f"\n> 利用者の意図・読者メモ: {intent}"

    return "\n\n".join([
        head.strip(),
        header_note,
        "\n\n".join(chosen),
        tail.strip(),
        "",
    ])


# ------------------------------------------------------------------ 24 種別自動推定

def detect_style(text: str, doc_name: str = "") -> Tuple[str, List[str]]:
    """本文とファイル名から 24 種別の最有力候補を推定する。迷えば ('general', candidates)。"""
    head = text[:1400]
    low_name = (doc_name or "").lower()
    scores: Dict[str, int] = {s: 0 for s in ALL_STYLES if s != "general"}

    # --- slides ---
    slide_seps = len(re.findall(r"^---\s*$", text, re.M))
    if slide_seps >= 2:
        scores["slides"] += 6
    if re.search(r"marp:\s*true|theme:|paginate:\s*true", head):
        scores["slides"] += 6
    if any(k in low_name for k in ("slide", "deck", "pitch", "スライド", "登壇")):
        scores["slides"] += 4

    # --- formal (規程・契約書・公用文) ---
    if len(re.findall(r"第[0-9０-９一二三四五六七八九十]+条", text)) >= 2:
        scores["formal"] += 8
    if re.search(r"(?:甲|乙)は|利用規約|プライバシーポリシー|就業規則|秘密保持契約|本規約|附則", text):
        scores["formal"] += 5
    if re.search(r"ものとする。|しなければならない。|差し支えない。", text):
        scores["formal"] += 3
    if any(k in low_name for k in ("contract", "policy", "terms", "規程", "規約", "契約")):
        scores["formal"] += 4

    # --- press-release ---
    if re.search(r"報道関係者各位|プレスリリース|PRESS RELEASE|ニュースリリース", head, re.I):
        scores["press-release"] += 9
    if re.search(r"本件に関するお問い合わせ|報道関係のお問い合わせ|会社概要", text):
        scores["press-release"] += 4
    if any(k in low_name for k in ("press", "release", "プレスリリース")):
        scores["press-release"] += 4

    # --- incident (障害報告) ---
    time_events = len(re.findall(r"(?:^|\s)\d{1,2}:\d{2}\s+", text, re.M))
    if re.search(r"障害報告|インシデント|ポストモーテム|障害発生|サービス障害", text):
        scores["incident"] += 7
    if time_events >= 3 and re.search(r"発生|検知|復旧|影響範囲|暫定対応|恒久対応", text):
        scores["incident"] += 6
    if any(k in low_name for k in ("incident", "postmortem", "障害")):
        scores["incident"] += 4

    # --- minutes (議事録) ---
    if re.search(r"議事録|ミーティングメモ|定例メモ|会議メモ", head):
        scores["minutes"] += 7
    min_hits = sum(1 for kw in ("日時", "出席者", "参加者", "議題", "決定事項", "ネクストアクション", "宿題") if kw in text)
    if min_hits >= 3:
        scores["minutes"] += 6
    if any(k in low_name for k in ("minutes", "mtg", "議事録")):
        scores["minutes"] += 4

    # --- pr (PR 説明・リリースノート) ---
    pr_heads = len(re.findall(r"^#{1,3}\s*(?:概要|変更点|背景|テスト|確認したこと|Summary|Changes|Test)", text, re.M | re.I))
    if pr_heads >= 2:
        scores["pr"] += 6
    if re.search(r"- \[[ xX]\]|Fixes #\d+|Closes #\d+|Pull Request|リリースノート|CHANGELOG", text, re.I):
        scores["pr"] += 5
    if any(k in low_name for k in ("pr", "pull", "changelog", "release-note")):
        scores["pr"] += 3

    # --- spec (要件定義書・設計書・PRD/RFC/ADR) ---
    if re.search(r"要件定義|機能要件|非機能要件|設計書|仕様書|PRD|RFC|ADR|受け入れ基準|エッジケース", text):
        scores["spec"] += 6
    if re.search(r"\b(?:MUST|SHOULD|MAY)\b|スキーマ|エンドポイント|API 仕様|データモデル", text):
        scores["spec"] += 3
    if any(k in low_name for k in ("spec", "prd", "rfc", "adr", "仕様", "要件", "設計")):
        scores["spec"] += 4

    # --- paper (論文・研究レポート) ---
    paper_hits = sum(1 for kw in ("本研究", "先行研究", "アブストラクト", "要旨", "参考文献", "実験結果", "有意差", "p <", "p<") if kw in text)
    if paper_hits >= 2:
        scores["paper"] += 7
    if len(re.findall(r"\[\d+\]|\([A-Z][a-z]+ et al\., \d{4}\)", text)) >= 2:
        scores["paper"] += 5
    if any(k in low_name for k in ("paper", "thesis", "論文", "研究")):
        scores["paper"] += 4

    # --- script (台詞・脚本・動画/音声台本) ---
    dialogue_lines = len(re.findall(r"^(?:[^\n「『：:]{1,12}[「『：:]|[「『])", text, re.M))
    if dialogue_lines >= 6:
        scores["script"] += 6
    if re.search(r"（SE|（BGM|ト書き|ナレーション|シーン\d|Scene\s*\d|【台本】|動画台本|スピーチ原稿", text, re.I):
        scores["script"] += 6
    if any(k in low_name for k in ("script", "台本", "脚本", "speech", "スピーチ")):
        scores["script"] += 4

    # --- interview (インタビュー・対談・導入事例) ---
    qa_marks = len(re.findall(r"^(?:──|Q\d*[.．:：]|A\d*[.．:：]|聞き手[:：]|インタビュアー)", text, re.M))
    if qa_marks >= 3:
        scores["interview"] += 7
    if re.search(r"インタビュー|導入事例|対談|にお話を伺いました|導入前の課題|導入後の効果", text):
        scores["interview"] += 5
    if any(k in low_name for k in ("interview", "case", "インタビュー", "事例", "対談")):
        scores["interview"] += 4

    # --- notice (公式お知らせ・メンテナンス・お詫び) ---
    if re.search(r"メンテナンスのお知らせ|価格改定のお知らせ|サービス終了のお知らせ|お詫びとお知らせ|重要なお知らせ|日頃より.*ご利用いただき", head):
        scores["notice"] += 8
    if re.search(r"お詫び申し上げます|ご迷惑をおかけし|対象となるお客様|メンテナンス日時", text):
        scores["notice"] += 4
    if any(k in low_name for k in ("notice", "announcement", "apology", "お知らせ", "お詫び")):
        scores["notice"] += 4

    # --- career (求人票・職務経歴書・採用広報) ---
    if re.search(r"募集要項|必須要件|歓迎要件|応募資格|選考フロー|職務経歴書|自己PR|志望動機|想定年収", text):
        scores["career"] += 7
    if any(k in low_name for k in ("career", "resume", "job", "求人", "採用", "職務経歴")):
        scores["career"] += 4

    # --- mail-magazine ---
    if re.search(r"^(?:件名|Subject|プレヘッダー)\s*[:：]", head, re.M):
        scores["mail-magazine"] += 4
    if re.search(r"メルマガ|メールマガジン|配信停止|配信解除|メールニュース", text):
        scores["mail-magazine"] += 6
    if re.search(r"いつも(?:ご覧|ご利用|お読み)いただき|お届けします|ご購読", head):
        scores["mail-magazine"] += 3
    if any(k in low_name for k in ("newsletter", "mag", "メルマガ")):
        scores["mail-magazine"] += 4

    # --- mail (メール・チャット) ---
    if re.search(r"^(?:お世話になっております|お疲れさまです|お疲れ様です|いつもお世話になって|.{1,15}(?:様|さま|さん|各位))\s*$", head, re.M):
        scores["mail"] += 5
    if re.search(r"よろしくお願いいたします|ご確認のほど|恐れ入りますが|お手数ですが", text):
        scores["mail"] += 3
    if len(text) <= 1200 and re.search(r"^(?:件名|Subject)\s*[:：]", head, re.M) and not re.search(r"配信停止|配信解除", text):
        scores["mail"] += 4
    if any(k in low_name for k in ("mail", "email", "chat", "メール")):
        scores["mail"] += 4

    # --- manual (マニュアル・手順書・FAQ) ---
    steps = len(re.findall(r"^\s*\d+[.)．]\s+", text, re.M))
    if re.search(r"マニュアル|手順書|操作手順|よくある質問|FAQ", head, re.I):
        scores["manual"] += 6
    if steps >= 4 and re.search(r"をクリック|を選択|を入力|ボタン|画面を開", text):
        scores["manual"] += 6
    if any(k in low_name for k in ("manual", "faq", "guide", "手順", "マニュアル")):
        scores["manual"] += 4

    # --- proposal ---
    for kw, w in (
        (r"企画書|提案書|稟議|起案", 6),
        (r"ご承認|承認をお願い|承認の可否|決裁", 4),
        (r"見積|概算|予算|費用対効果|投資対効果|導入効果", 3),
        (r"A案|B案|選択肢|比較案|導入スケジュール|背景と目的", 2),
    ):
        if re.search(kw, text):
            scores["proposal"] += w
    if any(k in low_name for k in ("proposal", "ringi", "提案", "企画", "稟議")):
        scores["proposal"] += 4

    # --- report ---
    for kw, w in (
        (r"報告書|調査報告|実績報告|経過報告|月次報告|週次報告", 6),
        (r"原因分析|振り返り|集計結果|推移|未確認|未決定", 3),
        (r"前年比|前月比|件数", 2),
    ):
        if re.search(kw, text):
            scores["report"] += w
    if any(k in low_name for k in ("report", "報告", "調査")):
        scores["report"] += 4

    # --- promo (紹介記事・宣伝文・LP) ---
    if re.search(r"今すぐ(?:申込|申し込み|登録|購入|試す)|無料体験|期間限定|キャンペーン|おすすめ\d+選|\d+選|こんなお悩み", text):
        scores["promo"] += 5
    if re.search(r"LP|ランディングページ|料金プラン|お客様の声|お申し込みはこちら", text):
        scores["promo"] += 4
    if any(k in low_name for k in ("promo", "lp", "sales", "宣伝", "紹介")):
        scores["promo"] += 4

    # --- sns (短文投稿) ---
    if len(text) <= 650 and not re.search(r"^#{1,3}\s+", text, re.M):
        if re.search(r"#\S+|🧵|👇|1/\d", text):
            scores["sns"] += 6
        elif len(text) <= 320 and text.count("\n\n") >= 2:
            scores["sns"] += 4
    if any(k in low_name for k in ("sns", "tweet", "post", "x-", "threads", "linkedin")):
        scores["sns"] += 5

    # --- article (技術記事) ---
    if "```" in text:
        scores["article"] += 5
    if re.search(r"実装|アーキテクチャ|API|SQL|Python|TypeScript|Docker|Kubernetes|Git|デプロイ|リファクタ", text):
        scores["article"] += 3
    if len(re.findall(r"^#{1,3}\s+", text, re.M)) >= 2 and "```" in text:
        scores["article"] += 2
    if any(k in low_name for k in ("tech", "article", "zenn", "qiita", "技術")):
        scores["article"] += 4

    # --- blog (解説・体験記ブログ・note) ---
    if len(re.findall(r"^#{1,3}\s+", text, re.M)) >= 2:
        scores["blog"] += 2
    if re.search(r"この記事では|本記事では|やってみた|試してみた|ノウハウ|体験記|振り返ってみると", text):
        scores["blog"] += 4
    if any(k in low_name for k in ("blog", "note", "ブログ")):
        scores["blog"] += 4

    # --- essay (エッセイ・随筆・コラム) ---
    if re.search(r"コラム|エッセイ|随筆|雑記", head):
        scores["essay"] += 6
    if any(k in low_name for k in ("essay", "column", "エッセイ", "コラム", "随筆")):
        scores["essay"] += 5

    # --- novel (小説・物語) ---
    quote_lines = len(re.findall(r"^「.+」\s*$", text, re.M))
    if quote_lines >= 4 and len(text) >= 400 and not re.search(r"^#{1,3}\s+", text, re.M):
        scores["novel"] += 5
    if any(k in low_name for k in ("novel", "story", "小説", "物語")):
        scores["novel"] += 5

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top_candidates = [k for k, sc in ranked if sc >= 4][:2]
    if not top_candidates:
        return "general", []

    best_style, best_score = ranked[0]
    second_style, second_score = ranked[1]

    # 重なり解消の優先ルール
    if best_style == "report" and scores["incident"] >= 6:
        return "incident", ["incident", "report"]
    if best_style == "mail" and scores["mail-magazine"] >= 6:
        return "mail-magazine", ["mail-magazine", "mail"]
    if best_style == "blog" and scores["article"] >= 6 and "```" in text:
        return "article", ["article", "blog"]

    # 僅差（1点差）で全く別系統が競っているときは安全に general へ倒し候補を添える
    if best_score < 5 and second_score >= best_score:
        return "general", top_candidates

    return best_style, top_candidates
