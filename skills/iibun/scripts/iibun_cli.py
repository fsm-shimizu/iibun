#!/usr/bin/env python3
"""iibun v2 統合 CLI エントリポイント。

サブコマンド:
  prepare   前処理・パス安全検査・スタイル推定・機械検出（26 検出器）・4,000 字超の節分割を 1 回で実行
  finalize  差分抽出・notes 照合・ハードゲート検査・Soft Warning 検査・成果物 3 点（final.md / record.md / report.html）書き出し
  dict      user 層辞書（iibun-local/dict/）の preview / add / retire / list

標準ライブラリのみで動作（SudachiPy は任意、Python 3.9+）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import iibun_advise as advise
import iibun_detect as det
import iibun_dict as idict
import iibun_guard as guard
import iibun_morph as morph
import iibun_profile as prof
import iibun_redline as redline

CORE_STYLES = prof.ALL_STYLES
LONG_DOC_THRESHOLD = 4000
SECTION_TARGET_CHARS = 2500

_INTERNAL_ID_RE = re.compile(
    r"\s*[（(]?(?:\b[A-Z]-\d+\b|\bu?-(?:ng|allow)-\d+\b|\b(?:ng|allow)-\d+\b|\b[HW]\d?_[A-Z_]+\b)[）)]?"
)


def _json_out(obj: object) -> None:
    json.dump(obj, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


def _clean_user_text(s: str) -> str:
    """利用者向け出力（record.md）から内部ルール ID を除去する。"""
    cleaned = _INTERNAL_ID_RE.sub("", str(s or ""))
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned.strip()


# ------------------------------------------------------------------ スタイル自動推定

def detect_style(text: str, doc_name: str = "") -> str:
    """本文とファイル名の手がかりから 24 プリセット種別のいずれかを推定する。迷えば general。"""
    best, _ = prof.detect_style(text, doc_name)
    return best


# ------------------------------------------------------------------ 長文の節分割

def split_sections(text: str, target: int = SECTION_TARGET_CHARS) -> List[Tuple[int, int]]:
    """見出し・段落境界でコードブロックを壊さずに約 target 字単位へ分割する。"""
    if len(text) <= LONG_DOC_THRESHOLD:
        return []

    lines = text.splitlines(keepends=True)
    # 各行の先頭オフセットとコードフェンス内外を走査
    heading_cuts: List[int] = []
    para_cuts: List[int] = []
    line_cuts: List[int] = []

    offset = 0
    in_fence: Optional[Tuple[str, int]] = None
    prev_blank = False
    for ln in lines:
        stripped = ln.strip()
        m_fence = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", ln.rstrip("\n"))
        if in_fence is None:
            if m_fence and not (m_fence.group(1)[0] == "`" and "`" in m_fence.group(2)):
                in_fence = (m_fence.group(1)[0], len(m_fence.group(1)))
            else:
                if offset > 0:
                    line_cuts.append(offset)
                    if re.match(r"^ {0,3}#{1,3}\s+", ln):
                        heading_cuts.append(offset)
                    if prev_blank and stripped:
                        para_cuts.append(offset)
        else:
            ch, length = in_fence
            if re.match(rf"^ {{0,3}}{re.escape(ch)}{{{length},}}[ \t]*$", ln.rstrip("\n")):
                in_fence = None
        prev_blank = (stripped == "")
        offset += len(ln)

    spans: List[Tuple[int, int]] = []
    pos = 0
    n = len(text)
    min_len = int(target * 0.55)
    max_len = int(target * 1.45)

    while pos < n:
        if n - pos <= max_len:
            spans.append((pos, n))
            break
        ideal = pos + target
        lo, hi = pos + min_len, min(n, pos + max_len)

        def _pick(cands: List[int]) -> Optional[int]:
            valid = [c for c in cands if lo <= c <= hi]
            return min(valid, key=lambda c: abs(c - ideal)) if valid else None

        cut = _pick(heading_cuts) or _pick(para_cuts) or _pick(line_cuts)
        if cut is None:
            # 範囲外の最も近い改行境界を探す
            after = [c for c in line_cuts if c > pos]
            cut = min(after, key=lambda c: abs(c - ideal)) if after else n
        spans.append((pos, cut))
        pos = cut

    return spans if len(spans) >= 2 else []


def _rebase_section_findings(
    text: str,
    findings: Sequence[Dict],
    sec_start: int,
    sec_end: int,
) -> List[Dict]:
    base_line = text[:sec_start].count("\n") + 1
    out: List[Dict] = []
    for f in findings:
        s0, e0 = int(f["span"]["start"]), int(f["span"]["end"])
        if sec_start <= s0 < sec_end:
            nf = dict(f)
            nf["span"] = {"start": s0 - sec_start, "end": min(e0, sec_end) - sec_start}
            nf["line"] = max(1, int(f.get("line", 1)) - base_line + 1)
            out.append(nf)
    return out


# ------------------------------------------------------------------ prepare

def _default_out_dir(workdir: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = workdir / "iibun-out" / stamp
    if not base.exists():
        return base
    for i in range(2, 100):
        cand = workdir / "iibun-out" / f"{stamp}-{i}"
        if not cand.exists():
            return cand
    return base


def _resolve_profile(scope: idict.Scope) -> Tuple[bool, Optional[Path], str]:
    """プロファイル（書き方の好み）を 2 階層で解決する。

    優先順:
      1. 作業フォルダの WORK/iibun-local/profile.md（案件・プロジェクト固有）
      2. 環境変数 IIBUN_PROFILE（空文字で明示無効化可能）
      3. ユーザー単位の ~/.config/iibun/profile.md または ~/.iibun/profile.md
    """
    local_profile = scope.local_dir / "profile.md"
    try:
        scope.check_user_path(local_profile)
        if local_profile.is_file():
            return True, local_profile, "workdir"
    except idict.OutOfScope:
        pass

    env_val = os.environ.get("IIBUN_PROFILE")
    if env_val is not None:
        env_clean = env_val.strip()
        if not env_clean or env_clean.lower() in ("none", "off", "0"):
            return False, None, "none"
        ep = Path(env_clean).expanduser()
        if ep.is_file():
            return True, ep.resolve(), "env"
        return False, None, "none"

    home = Path.home()
    for candidate in (home / ".config" / "iibun" / "profile.md", home / ".iibun" / "profile.md"):
        try:
            if candidate.is_file():
                return True, candidate.resolve(), "user"
        except OSError:
            continue
    return False, None, "none"


def cmd_prepare(args: argparse.Namespace) -> int:
    try:
        scope = idict.Scope(args.workdir)
        if args.stdin and args.doc:
            raise ValueError("--doc と --stdin は同時に指定できません。")
        if not args.stdin and not args.doc:
            raise ValueError("--doc または --stdin のいずれかを指定してください。")

        if args.stdin:
            raw_in = sys.stdin.read()
            orig = raw_in.replace("\r\n", "\n").replace("\r", "\n")
            if not orig.strip():
                raise ValueError("標準入力が空です。")
            doc_path_str = "<stdin>"
            doc_name = args.title or "チャット入力"
        else:
            doc_rp = scope.allow_document(args.doc)
            if not doc_rp.is_file():
                raise FileNotFoundError(f"文書ファイルが見つかりません: {args.doc}")
            orig = idict.read_text_normalized(doc_rp)
            doc_path_str = str(doc_rp)
            doc_name = args.title or doc_rp.name

        out_dir = scope.check_out_dir(args.out) if args.out else _default_out_dir(scope.workdir)
        scope.check_out_dir(out_dir)
        work_dir = out_dir / "_work"
        work_dir.mkdir(parents=True, exist_ok=True)

        attr_overrides = prof.parse_attr_overrides(getattr(args, "attr", []))
        if args.style:
            style_req = prof.normalize_style_name(args.style)
            style_auto = False
            style_candidates: List[str] = []
        else:
            style_req, style_candidates = prof.detect_style(orig, doc_name)
            style_auto = True

        # ユーザー独自スタイルがある場合はパス安全検査を通してから解決する
        custom_cand = scope.local_dir / "styles" / f"{style_req}.md"
        if custom_cand.exists():
            scope.check_user_path(custom_cand)
        profile = prof.resolve_profile(
            scope.skill_dir,
            style_req,
            attr_overrides=attr_overrides,
            local_dir=scope.local_dir,
        )
        style = str(profile["style"])
        style_off = list(profile["detect_off"])
        style_on = list(profile["detect_on"])
        style_dict_off = list(profile["dict_off_ids"])
        dict_warnings: List[str] = []
        merged_dict, _ = idict.load_all_dicts(scope, domain_paths=args.domain_dict, warnings=dict_warnings)
    except idict.OutOfScope as e:
        _json_out({"status": "error", "error": str(e)})
        return 3
    except (OSError, ValueError, idict.FormatError, UnicodeDecodeError) as e:
        _json_out({"status": "error", "error": str(e)})
        return 2

    orig_path = idict.write_text_lf(work_dir / "orig.md", orig)

    excluded: Dict[str, int] = {}
    findings = det.detect(
        orig,
        dict_rows=merged_dict,
        disabled=style_off,
        fixed_phrases=args.fixed,
        use_morph=True,
        style=style,
        excluded=excluded,
        disabled_dict_ids=style_dict_off,
        opt_in=style_on,
    )
    matching = "sudachi" if morph.available() else "simple"

    # この文書専用のルールパック（active_rules.md）と、--advise 時の専用レンズ（active_advise.md）を動的生成
    intent = (getattr(args, "intent", None) or "").strip()
    keep_md = scope.read_skill_file("rules/keep.md")
    judgment_md = scope.read_skill_file("rules/judgment.md")
    active_rules_text = prof.compile_active_rules(profile, keep_md, judgment_md, intent=intent)
    active_rules_path = idict.write_text_lf(work_dir / "active_rules.md", active_rules_text)

    active_advise_path: Optional[Path] = None
    if getattr(args, "advise", False):
        advise_md = scope.read_skill_file("references/advise.md")
        active_advise_text = prof.compile_active_advise(profile, advise_md, intent=intent)
        active_advise_path = idict.write_text_lf(work_dir / "active_advise.md", active_advise_text)

    has_profile, profile_path, profile_source = _resolve_profile(scope)

    sections_meta: List[Dict] = []
    sec_spans = split_sections(orig)
    for idx, (s0, e0) in enumerate(sec_spans, start=1):
        sec_text = orig[s0:e0]
        sec_file = idict.write_text_lf(work_dir / f"sec{idx}.md", sec_text)
        sec_findings = _rebase_section_findings(orig, findings, s0, e0)
        trailing_nl = len(sec_text) - len(sec_text.rstrip("\n"))
        sections_meta.append({
            "index": idx,
            "file": str(sec_file),
            "edited_file": str(work_dir / f"sec{idx}-edited.md"),
            "notes_file": str(work_dir / f"sec{idx}-notes.json"),
            "start": s0,
            "end": e0,
            "char_count": len(sec_text),
            "trailing_newlines": trailing_nl,
            "finding_count": len(sec_findings),
            "findings": sec_findings,
        })

    macro_metrics = advise.analyze_macro(orig, style, intent=intent) if getattr(args, "advise", False) else None
    profile_summary = {
        "detect_off": style_off,
        "detect_on": style_on,
        "dict_off_count": len(style_dict_off),
        "judgment_off": list(profile["judgment_off"]),
        "judgment_focus": list(profile["judgment_focus"]),
        "advise_lenses": list(profile["advise_lenses"]),
    }

    workpack = {
        "version": 2,
        "doc_path": doc_path_str,
        "doc_name": doc_name,
        "out_dir": str(out_dir),
        "orig_path": str(orig_path),
        "orig_sha256": det.text_sha256(orig),
        "style": style,
        "style_label": str(profile["label"]),
        "style_auto": style_auto,
        "style_candidates": style_candidates,
        "attrs": profile["attrs"],
        "attr_overrides": attr_overrides,
        "profile_summary": profile_summary,
        "active_rules_path": str(active_rules_path),
        "active_advise_path": str(active_advise_path) if active_advise_path else None,
        "intent": intent or None,
        "advise_enabled": bool(getattr(args, "advise", False)),
        "macro_metrics": macro_metrics,
        "char_count": len(orig),
        "matching": matching,
        "fixed_phrases": list(args.fixed),
        "domain_dicts": [str(scope.allow_document(p)) for p in args.domain_dict],
        "has_profile": has_profile,
        "profile_path": str(profile_path) if has_profile and profile_path else None,
        "profile_source": profile_source,
        "dict_warnings": dict_warnings,
        "excluded": dict(sorted(excluded.items())),
        "findings": findings,
        "sections": sections_meta,
    }
    workpack_path = idict.write_text_lf(
        work_dir / "workpack.json",
        json.dumps(workpack, ensure_ascii=False, indent=2) + "\n",
    )

    summary = {
        "status": "ok",
        "doc_name": doc_name,
        "out_dir": str(out_dir),
        "orig_path": str(orig_path),
        "workpack_path": str(workpack_path),
        "active_rules_path": str(active_rules_path),
        "active_advise_path": str(active_advise_path) if active_advise_path else None,
        "style": style,
        "style_label": str(profile["label"]),
        "style_auto": style_auto,
        "style_candidates": style_candidates,
        "attrs": profile["attrs"],
        "attr_overrides": attr_overrides,
        "profile_summary": profile_summary,
        "intent": intent or None,
        "advise_enabled": bool(getattr(args, "advise", False)),
        "macro_metrics": macro_metrics,
        "char_count": len(orig),
        "matching": matching,
        "has_profile": has_profile,
        "profile_path": str(profile_path) if has_profile and profile_path else None,
        "profile_source": profile_source,
        "finding_count": len(findings),
        "fix_count": sum(1 for f in findings if f.get("action") == "fix"),
        "flag_count": sum(1 for f in findings if f.get("action") == "flag"),
        "findings": findings,
        "sections": [
            {
                "index": s["index"],
                "file": s["file"],
                "edited_file": s["edited_file"],
                "notes_file": s["notes_file"],
                "char_count": s["char_count"],
                "finding_count": s["finding_count"],
            }
            for s in sections_meta
        ],
        "dict_warnings": dict_warnings,
    }
    _json_out(summary)
    return 0


# ------------------------------------------------------------------ finalize

def _load_or_assemble_edited(
    scope: idict.Scope,
    work_dir: Path,
    workpack: Dict,
    edited_arg: Optional[str],
) -> Tuple[str, Path]:
    if edited_arg:
        rp = scope.allow_document(edited_arg)
        return idict.read_text_normalized(rp), rp

    default_edited = work_dir / "edited.md"
    sections = workpack.get("sections") or []
    use_sections = False
    if sections:
        sec_files = [Path(sec["edited_file"]) for sec in sections]
        if not default_edited.is_file():
            use_sections = True
        elif all(ef.is_file() for ef in sec_files):
            # 再 finalize 時に sec*-edited.md が更新されていれば結合し直す
            if max(ef.stat().st_mtime_ns for ef in sec_files) > default_edited.stat().st_mtime_ns:
                use_sections = True

    if default_edited.is_file() and not use_sections:
        scope.check_user_path(default_edited)
        return idict.read_text_normalized(default_edited), default_edited

    if sections and use_sections:
        parts: List[str] = []
        missing: List[str] = []
        for idx, sec in enumerate(sections):
            ef = Path(sec["edited_file"])
            scope.check_user_path(ef)
            if not ef.is_file():
                missing.append(str(ef))
                continue
            chunk = idict.read_text_normalized(ef)
            # 節境界で改行が消えて次節の見出しが結合しないよう、元節の末尾改行数を保持する
            if idx < len(sections) - 1:
                want_nl = int(sec.get("trailing_newlines", 1))
                cur_nl = len(chunk) - len(chunk.rstrip("\n"))
                if cur_nl < want_nl:
                    chunk += "\n" * (want_nl - cur_nl)
            parts.append(chunk)
        if missing:
            raise FileNotFoundError(f"節の編集ファイルが不足しています: {', '.join(missing)}")
        assembled = "".join(parts)
        idict.write_text_lf(default_edited, assembled)
        return assembled, default_edited

    raise FileNotFoundError(f"編集後のファイルが見つかりません: {default_edited}")


def _load_or_merge_notes(
    scope: idict.Scope,
    work_dir: Path,
    workpack: Dict,
    notes_arg: Optional[str],
) -> Dict:
    empty = {"policy": [], "changes": [], "kept": [], "ask": []}
    if notes_arg:
        rp = scope.allow_document(notes_arg)
        data = json.loads(idict.read_text_normalized(rp))
        return data if isinstance(data, dict) else empty

    default_notes = work_dir / "notes.json"
    sections = workpack.get("sections") or []
    use_section_notes = False
    if sections:
        sec_note_files = [Path(sec["notes_file"]) for sec in sections if Path(sec["notes_file"]).is_file()]
        if not default_notes.is_file():
            use_section_notes = True
        elif sec_note_files:
            # 再 finalize 時に sec*-notes.json が更新されていればマージし直す
            if max(nf.stat().st_mtime_ns for nf in sec_note_files) > default_notes.stat().st_mtime_ns:
                use_section_notes = True

    if default_notes.is_file() and not use_section_notes:
        scope.check_user_path(default_notes)
        data = json.loads(idict.read_text_normalized(default_notes))
        return data if isinstance(data, dict) else empty

    if sections and use_section_notes:
        merged: Dict = {"policy": [], "changes": [], "kept": [], "ask": [], "edge": [], "proposals": []}
        found_any = False
        for sec in sections:
            nf = Path(sec["notes_file"])
            if nf.is_file():
                scope.check_user_path(nf)
                found_any = True
                data = json.loads(idict.read_text_normalized(nf))
                if not isinstance(data, dict):
                    continue
                if data.get("style") and not merged.get("style"):
                    merged["style"] = data["style"]
                for p in data.get("policy") or []:
                    if p and p not in merged["policy"] and len(merged["policy"]) < 3:
                        merged["policy"].append(p)
                for ch in data.get("changes") or []:
                    if isinstance(ch, dict):
                        merged["changes"].append(ch)
                for k in data.get("kept") or []:
                    if k and k not in merged["kept"]:
                        merged["kept"].append(k)
                for a in data.get("ask") or []:
                    if a and a not in merged["ask"] and len(merged["ask"]) < 5:
                        merged["ask"].append(a)
                for e in data.get("edge") or []:
                    if e and e not in merged["edge"] and len(merged["edge"]) < 2:
                        merged["edge"].append(e)
                for pr in data.get("proposals") or []:
                    if isinstance(pr, dict) and len(merged["proposals"]) < 3:
                        merged["proposals"].append(pr)
        if found_any:
            idict.write_text_lf(default_notes, json.dumps(merged, ensure_ascii=False, indent=2) + "\n")
            return merged

    return empty


def _build_record_md(
    workpack: Dict,
    orig: str,
    final: str,
    changes: Sequence[Dict],
    stats: Dict,
    notes: Dict,
    soft_warnings: Sequence[Dict],
) -> str:
    """利用者向けの短い記録（record.md）をです・ます調・内部 ID なしで組み立てる。"""
    doc_name = workpack.get("doc_name", "")
    style = workpack.get("style", "general")
    overrides = workpack.get("attr_overrides") or {}
    style_disp = style + (
        f"（{', '.join(f'{k}={v}' for k, v in overrides.items())}）" if overrides else ""
    )
    matching = workpack.get("matching", "simple")
    n_changes = len(changes)
    ratio_pct = round(float(stats.get("changed_ratio", 0.0)) * 100, 1)

    if n_changes == 0:
        status_lines = [
            f"- 完了しました（対象: {doc_name}／スタイル: {style_disp}）。",
            "- 原文のまま読みやすく整っているため、本文の変更は 0 件です。",
        ]
    else:
        status_lines = [
            f"- 完了しました（対象: {doc_name}／スタイル: {style_disp}）。",
            f"- {len(orig)} 字から {len(final)} 字へ整え、{n_changes} ヶ所（全 {stats['total_sentences']} 文中 {stats['changed_sentences']} 文、{ratio_pct}%）を修正しました。",
        ]

    policies = [_clean_user_text(p) for p in (notes.get("policy") or []) if _clean_user_text(p)][:3]
    if not policies:
        policies = ["原文の意味・数値・条件・書き手のトーンを保ちながら、読みやすさを損なう箇所だけを整えました。"]

    change_lines: List[str] = []
    for idx, ch in enumerate(changes, start=1):
        b = ch["before"].replace("\n", " ").strip()
        a = ch["after"].replace("\n", " ").strip()
        b_disp = (b[:40] + "…") if len(b) > 40 else (b or "（追記）")
        a_disp = (a[:40] + "…") if len(a) > 40 else (a or "（削除）")
        reason = _clean_user_text(ch.get("reason", ""))
        line = f"- {idx}. 「{b_disp}」→「{a_disp}」"
        if reason:
            line += f"（{reason}）"
        change_lines.append(line)
    if not change_lines:
        change_lines = ["- なし"]

    kept_lines = [f"- {_clean_user_text(k)}" for k in (notes.get("kept") or []) if _clean_user_text(k)]
    if not kept_lines:
        kept_lines = ["- なし"]

    ask_lines = [f"- {_clean_user_text(a)}" for a in (notes.get("ask") or []) if _clean_user_text(a)][:5]
    if not ask_lines:
        ask_lines = ["- なし"]

    unexplained = [w for w in soft_warnings if not w.get("explained")]
    match_label = "形態素解析あり（Sudachi）" if matching == "sudachi" else "文字列照合"
    prof_src = workpack.get("profile_source") or ("workdir" if workpack.get("has_profile") else "none")
    prof_label_map = {
        "workdir": "適用済み（作業フォルダ）",
        "user": "適用済み（ユーザー設定）",
        "env": "適用済み（環境変数指定）",
        "none": "なし（共通ルールのみで推敲）",
    }
    prof_label = prof_label_map.get(str(prof_src), "なし（共通ルールのみで推敲）")
    check_lines = [
        f"- 機械検出（{match_label}）を実施し、該当箇所と確認候補を点検しました。",
        f"- 利用者プロファイル: {prof_label}。",
        "- 保護区間（コード・URL・固定文言）、数値の欠落・追加、Markdown 構造の整合性を検証し、問題ありませんでした。",
    ]
    if unexplained:
        check_lines.append(f"- 意味・整合性の自動注意が {len(unexplained)} 件あります。必要に応じて修正報告の該当欄をご確認ください。")
    else:
        check_lines.append("- 意味・表記の一貫性に関する未説明の自動注意はありませんでした。")

    edge_items = [_clean_user_text(e) for e in (notes.get("edge") or []) if _clean_user_text(e)][:2]
    raw_props = [p for p in (notes.get("proposals") or []) if isinstance(p, dict)][:3]

    parts = [
        "# 推敲の記録",
        "",
        "## 1. 状態",
        *status_lines,
        "",
        "## 2. 編集方針",
        *(f"- {p}" for p in policies),
        "",
        "## 3. 変えた所",
        *change_lines,
        "",
        "## 4. 残した所",
        *kept_lines,
        "",
        "## 5. 書き手に確かめたい点",
        *ask_lines,
        "",
        "## 6. 実行した検査",
        *check_lines,
    ]
    if edge_items or raw_props:
        parts.extend(["", "## 7. 追加の編集提案"])
        if edge_items:
            parts.append("- **この文章の核（残すべき良さ）**: " + "／".join(edge_items))
        if raw_props:
            for idx, pr in enumerate(raw_props, start=1):
                prio = str(pr.get("priority", "")).strip().lower()
                prio_lbl = "重要" if prio == "high" else ("任意" if prio == "optional" else "")
                tsec = _clean_user_text(pr.get("target_section", ""))
                prem = _clean_user_text(pr.get("premise", ""))
                topic = _clean_user_text(pr.get("topic", ""))
                diag = _clean_user_text(pr.get("diagnosis", ""))
                prop = _clean_user_text(pr.get("proposal", ""))
                eff = _clean_user_text(pr.get("expected_effect", ""))
                head = f"- **提案 {idx}" + (f"［{prio_lbl}］" if prio_lbl else "") + (f"（{topic}）" if topic else "") + "**"
                if tsec:
                    head += f"［対象: {tsec}］"
                if prem:
                    head += f"［前提: {prem}］"
                detail_bits = [x for x in (diag, prop, f"期待効果: {eff}" if eff else "") if x]
                parts.append(head + ": " + " ".join(detail_bits))
        else:
            parts.append("- 構成・論点レベルでの追加提案はありません（現行の設計で十分に機能しています）。")
    parts.append("")
    return "\n".join(parts)


def cmd_finalize(args: argparse.Namespace) -> int:
    try:
        scope = idict.Scope(args.workdir)
        out_dir = scope.check_out_dir(args.out)
        work_dir = out_dir / "_work"
        orig_path = work_dir / "orig.md"
        wp_path = work_dir / "workpack.json"
        scope.check_user_path(orig_path)
        scope.check_user_path(wp_path)
        if not orig_path.is_file() or not wp_path.is_file():
            raise FileNotFoundError(f"prepare の出力（orig.md / workpack.json）が {work_dir} に見つかりません。")

        orig = idict.read_text_normalized(orig_path)
        workpack = json.loads(idict.read_text_normalized(wp_path))
        edited, edited_path = _load_or_assemble_edited(scope, work_dir, workpack, args.edited)
        notes = _load_or_merge_notes(scope, work_dir, workpack, args.notes)
    except idict.OutOfScope as e:
        _json_out({"status": "error", "error": str(e)})
        return 3
    except (OSError, ValueError, json.JSONDecodeError) as e:
        _json_out({"status": "error", "error": str(e)})
        return 2

    diff_res = guard.compute_changes(orig, edited, notes.get("changes"))
    changes: List[Dict] = diff_res["changes"]

    fixed_phrases = workpack.get("fixed_phrases") or []
    orig_findings = workpack.get("findings") or []
    gate_res = guard.check_hard_gates(
        orig,
        edited,
        fixed_phrases=fixed_phrases,
        notes_changes=notes.get("changes"),
        orig_findings=orig_findings,
    )
    hard_errors = gate_res["hard_errors"]
    num_warnings = gate_res["soft_warnings"]

    # W_NUM_FREQ で該当数値を含む変更に reason が付いていれば explained=True にする
    for nw in num_warnings:
        val = str(nw.get("value", ""))
        if val and any(
            (val in ch.get("before", "") or val in ch.get("after", "")) and str(ch.get("reason", "")).strip()
            for ch in changes
        ):
            nw["explained"] = True

    # 編集後本文へ 1 回だけ機械検出を実行して W_NEW_FIX / W_CONSISTENCY を調べる
    # finalize --style または notes.json の "style" が指定されていれば record.md と検証スタイルに反映する
    override_style = args.style or (notes.get("style") if isinstance(notes.get("style"), str) else None)
    attr_overrides = dict(workpack.get("attr_overrides") or {})
    if getattr(args, "attr", None):
        attr_overrides.update(prof.parse_attr_overrides(args.attr))
    req_style = prof.normalize_style_name(override_style) if override_style else str(workpack.get("style", "general"))
    try:
        custom_cand = scope.local_dir / "styles" / f"{req_style}.md"
        if custom_cand.exists():
            scope.check_user_path(custom_cand)
        profile = prof.resolve_profile(
            scope.skill_dir,
            req_style,
            attr_overrides=attr_overrides,
            local_dir=scope.local_dir,
        )
        style = str(profile["style"])
        workpack = dict(workpack, style=style, attr_overrides=attr_overrides)
        style_off = list(profile["detect_off"])
        style_on = list(profile["detect_on"])
        style_dict_off = list(profile["dict_off_ids"])
    except (ValueError, OSError):
        style = workpack.get("style", "general")
        style_off, style_on, style_dict_off = [], [], []
    domain_dicts = [p for p in (workpack.get("domain_dicts") or []) if Path(p).is_file()]
    dict_warnings: List[str] = []
    merged_dict, _ = idict.load_all_dicts(scope, domain_paths=domain_dicts, warnings=dict_warnings)
    new_findings = det.detect(
        edited,
        dict_rows=merged_dict,
        disabled=style_off,
        fixed_phrases=fixed_phrases,
        use_morph=True,
        style=style,
        disabled_dict_ids=style_dict_off,
        opt_in=style_on,
    )

    soft_warnings = num_warnings + guard.check_soft_warnings(
        orig,
        edited,
        changes,
        orig_findings=orig_findings,
        new_findings=new_findings,
        dict_rows=merged_dict,
    )
    unexplained = [w for w in soft_warnings if not w.get("explained")]

    verify = {
        "status": "hard_gate_failed" if hard_errors else "ok",
        "out_dir": str(out_dir),
        "edited_path": str(edited_path),
        "edit_count": len(changes),
        "total_sentences": diff_res["total_sentences"],
        "changed_sentences": diff_res["changed_sentences"],
        "changed_ratio": diff_res["changed_ratio"],
        "hard_errors": hard_errors,
        "soft_warnings": soft_warnings,
        "unexplained_warning_count": len(unexplained),
        "changes": changes,
    }
    idict.write_text_lf(work_dir / "verify.json", json.dumps(verify, ensure_ascii=False, indent=2) + "\n")

    if hard_errors:
        _json_out({
            "status": "hard_gate_failed",
            "out_dir": str(out_dir),
            "hard_errors": hard_errors,
            "soft_warnings": soft_warnings,
        })
        return 2

    # ハードゲート通過: OUT 直下には final.md / record.md / report.html の 3 ファイルのみ書き出す
    final_path = idict.write_text_lf(out_dir / "final.md", edited)
    record_md = _build_record_md(workpack, orig, edited, changes, diff_res, notes, soft_warnings)
    record_path = idict.write_text_lf(out_dir / "record.md", record_md)

    chara_uri = ""
    icon_uri = ""
    try:
        chara_uri = redline.data_uri(scope.read_skill_file("assets/iibun-character.svg"))
    except OSError:
        pass
    try:
        icon_uri = redline.data_uri(scope.read_skill_file("assets/iibun-icon.svg"))
    except OSError:
        pass

    edge_items = [_clean_user_text(e) for e in (notes.get("edge") or []) if _clean_user_text(e)][:2]
    proposals = []
    for pr in (notes.get("proposals") or []):
        if not isinstance(pr, dict):
            continue
        prio_raw = str(pr.get("priority", "")).strip().lower()
        prio = prio_raw if prio_raw in ("high", "optional") else ""
        proposals.append({
            "priority": prio,
            "target_section": _clean_user_text(pr.get("target_section", "")),
            "premise": _clean_user_text(pr.get("premise", "")),
            "topic": _clean_user_text(pr.get("topic", "")),
            "diagnosis": _clean_user_text(pr.get("diagnosis", "")),
            "proposal": _clean_user_text(pr.get("proposal", "")),
            "expected_effect": _clean_user_text(pr.get("expected_effect", "")),
        })
        if len(proposals) >= 3:
            break

    title = f"対象: {workpack.get('doc_name', '')}" if workpack.get("doc_name") else ""
    report_html = redline.build(
        orig=orig,
        final=edited,
        changes=changes,
        record=record_md,
        title=title,
        character=chara_uri,
        icon=icon_uri,
        findings=orig_findings,
        soft_warnings=soft_warnings,
        edge=edge_items,
        proposals=proposals,
    )
    report_path = idict.write_text_lf(out_dir / "report.html", report_html)

    _json_out({
        "status": "ok",
        "out_dir": str(out_dir),
        "edit_count": len(changes),
        "changed_sentences": diff_res["changed_sentences"],
        "total_sentences": diff_res["total_sentences"],
        "changed_ratio": diff_res["changed_ratio"],
        "soft_warnings": soft_warnings,
        "unexplained_warning_count": len(unexplained),
        "proposal_count": len(proposals),
        "files": {
            "final": str(final_path),
            "record": str(record_path),
            "report": str(report_path),
        },
    })
    return 0


# ------------------------------------------------------------------ dict サブコマンド

def cmd_dict(args: argparse.Namespace) -> int:
    try:
        scope = idict.Scope(args.workdir)
        if args.dict_cmd == "preview":
            res = idict.preview_term(
                scope,
                term=args.term,
                value=args.value,
                replace=args.replace or "",
                condition=args.condition or "",
                doc_path=args.doc,
            )
        elif args.dict_cmd == "add":
            res = idict.add_term(
                scope,
                term=args.term,
                value=args.value,
                replace=args.replace or "",
                condition=args.condition or "",
                level=args.level,
                reason=args.reason or "",
            )
        elif args.dict_cmd == "retire":
            res = idict.retire_term(scope, term=args.term, reason=args.reason or "")
        elif args.dict_cmd == "list":
            res = idict.list_dict(scope)
        else:
            raise ValueError(f"未知の dict サブコマンドです: {args.dict_cmd}")
    except idict.OutOfScope as e:
        _json_out({"status": "error", "error": str(e)})
        return 3
    except (OSError, ValueError, idict.FormatError, UnicodeDecodeError) as e:
        _json_out({"status": "error", "error": str(e)})
        return 2

    _json_out(res)
    return 0


# ------------------------------------------------------------------ 引数パーサ

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="iibun_cli.py", description="iibun v2 統合 CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare", help="前処理と機械検出を実行する")
    p_prep.add_argument("--workdir", required=True, help="作業フォルダ")
    p_prep.add_argument("--doc", default=None, help="対象文書のパス（--stdin と排他）")
    p_prep.add_argument("--stdin", action="store_true", help="標準入力から本文を受け取る（チャット直貼り・直前返答用）")
    p_prep.add_argument("--title", default=None, help="文書タイトル（省略時はファイル名または「チャット入力」）")
    p_prep.add_argument("--out", default=None, help="出力先フォルダ（省略時は WORK/iibun-out/<日時>）")
    p_prep.add_argument("--style", default=None, help="文書スタイル（24種・別名・独自スタイル可。省略時は自動推定）")
    p_prep.add_argument("--attr", action="append", default=[], help="7軸属性の上書き（例: goal=persuade,audience=external）")
    p_prep.add_argument("--fixed", action="append", default=[], help="直さない固定文言（複数指定可）")
    p_prep.add_argument("--domain-dict", action="append", default=[], help="domain 層辞書 TSV（複数指定可）")
    p_prep.add_argument("--intent", default=None, help="読者や目的の 1 行メモ（任意。推測のズレを防ぐ）")
    p_prep.add_argument("--advise", action="store_true", help="オプトイン: 上位編集提案用の大域メトリクスを計測する")
    p_prep.set_defaults(func=cmd_prepare)

    p_fin = sub.add_parser("finalize", help="検証と成果物 3 点の書き出しを実行する")
    p_fin.add_argument("--workdir", required=True, help="作業フォルダ")
    p_fin.add_argument("--out", required=True, help="prepare が作った出力フォルダ")
    p_fin.add_argument("--edited", default=None, help="編集済み本文のパス（省略時は OUT/_work/edited.md）")
    p_fin.add_argument("--notes", default=None, help="編集メモ JSON のパス（省略時は OUT/_work/notes.json）")
    p_fin.add_argument("--style", default=None, help="実際に適用したスタイルで記録を上書きする")
    p_fin.add_argument("--attr", action="append", default=[], help="7軸属性の上書き（記録・再検証用）")
    p_fin.set_defaults(func=cmd_finalize)

    p_dict = sub.add_parser("dict", help="user 層辞書（iibun-local/dict/）を管理する")
    dsub = p_dict.add_subparsers(dest="dict_cmd", required=True)

    d_prev = dsub.add_parser("preview", help="辞書追加の事前プレビュー（dry-run）")
    d_prev.add_argument("--workdir", required=True)
    d_prev.add_argument("--term", required=True)
    d_prev.add_argument("--value", required=True, choices=idict.VALID_VALUES)
    d_prev.add_argument("--replace", default="")
    d_prev.add_argument("--condition", default="")
    d_prev.add_argument("--doc", default=None)
    d_prev.set_defaults(func=cmd_dict)

    d_add = dsub.add_parser("add", help="user 層辞書へ語を追加・更新する")
    d_add.add_argument("--workdir", required=True)
    d_add.add_argument("--term", required=True)
    d_add.add_argument("--value", required=True, choices=idict.VALID_VALUES)
    d_add.add_argument("--replace", default="")
    d_add.add_argument("--condition", default="")
    d_add.add_argument("--level", default=None, choices=("要修正", "要確認"))
    d_add.add_argument("--reason", default="")
    d_add.set_defaults(func=cmd_dict)

    d_ret = dsub.add_parser("retire", help="語を廃止する（同梱辞書の無効化にも対応）")
    d_ret.add_argument("--workdir", required=True)
    d_ret.add_argument("--term", required=True)
    d_ret.add_argument("--reason", default="")
    d_ret.set_defaults(func=cmd_dict)

    d_list = dsub.add_parser("list", help="辞書の構成と上書き状況を一覧表示する")
    d_list.add_argument("--workdir", required=True)
    d_list.set_defaults(func=cmd_dict)

    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
