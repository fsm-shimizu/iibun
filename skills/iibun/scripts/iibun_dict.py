#!/usr/bin/env python3
"""iibun v2 辞書・パス安全管理モジュール。

役割:
  - Scope: 作業フォルダ外の参照（パス・トラバーサル / symlink）と認証情報ファイル名を遮断する。
  - read_text_normalized / write_text_lf: CRLF/CR を許容して読み込み、常に UTF-8 LF で原子的に書き出す。
  - read_dict / merge_layers: 12 列 TSV 辞書（ng.tsv / allow.tsv）の寛容な読み込みと 3 層統合（user > domain > bundled）。
  - preview_term / add_term / retire_term / list_dict: user 層（iibun-local/dict/）の軽量 CRUD と監査ログ（log.tsv）。

標準ライブラリのみで動作する（Python 3.9+）。
"""
from __future__ import annotations

import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import iibun_markdown as mv

LOCAL_DIR = "iibun-local"
DICT_FILES = ("ng.tsv", "allow.tsv")
LOG_NAME = "log.tsv"
LAYER_ORDER = ("user", "domain", "bundled")

COLUMNS = [
    "id", "term", "value", "replace", "level", "condition",
    "unit", "source", "evidence", "layer", "status", "note",
]
LOG_COLUMNS = ["日時", "操作", "id", "語", "種別", "層", "理由"]
VALID_VALUES = ("restricted", "normalized", "allowed", "banned")
VALID_LEVELS = ("要修正", "要確認", "")
DEFAULT_LEVEL = {
    "normalized": "要修正",
    "restricted": "要確認",
    "banned": "要確認",
    "allowed": "",
}
MULTI_SEP = "／"

CRED_NAME = re.compile(
    r"^\.env(?:\.|$)|\.pem$|\.key$|^id_rsa|credential|secret|password",
    re.IGNORECASE,
)


class OutOfScope(PermissionError):
    """許可範囲外のパス、または認証情報ファイル名が指定された。"""


class FormatError(ValueError):
    """辞書 TSV や入力値の形式エラー。"""


def _real(path) -> Path:
    return Path(os.path.realpath(os.fspath(path)))


def _inside(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


def read_text_normalized(path) -> str:
    """UTF-8（BOM あり含む）を読み込み、CRLF / CR を LF に正規化して返す。"""
    raw = Path(path).read_bytes()
    text = raw.decode("utf-8-sig")
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text


def write_text_lf(path, text: str) -> Path:
    """改行を LF にそろえ、一時ファイル経由で原子的に UTF-8 書き出しする。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    fd, tmp_name = tempfile.mkstemp(prefix=".iibun-tmp-", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(normalized)
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return target


def split_multi(value: str) -> List[str]:
    return [v.strip() for v in str(value).split(MULTI_SEP) if v.strip()]


class Scope:
    """パス安全検査と安全な読み書きを提供するヘルパー。"""

    def __init__(self, workdir, skill_dir=None):
        self.workdir = _real(workdir)
        default_skill = Path(__file__).resolve().parent.parent  # scripts/ の 1 つ上が skills/iibun/
        self.skill_dir = _real(skill_dir if skill_dir is not None else default_skill)
        self.local_dir = self.workdir / LOCAL_DIR
        self._granted: Set[Path] = set()

    def _check_cred(self, rp: Path, base: Path, orig) -> None:
        try:
            rel_parts = rp.relative_to(base).parts
        except ValueError:
            rel_parts = (rp.name,)
        for part in rel_parts:
            if CRED_NAME.search(part):
                raise OutOfScope(f"認証情報らしい名前のパスは扱いません: {orig}")

    def check_user_path(self, path, allow_dir: bool = False) -> Path:
        rp = _real(path)
        if not _inside(rp, self.workdir):
            raise OutOfScope(f"作業フォルダ（{self.workdir}）の外です: {path}")
        if rp == self.workdir and not allow_dir:
            raise OutOfScope(f"作業フォルダ自体はファイルとして指定できません: {path}")
        self._check_cred(rp, self.workdir, path)
        return rp

    def _check_under(self, base: Path, rel) -> Path:
        real_base = _real(base)
        rp = _real(real_base / rel)
        if not _inside(rp, real_base):
            raise OutOfScope(f"{real_base} の外です: {rel}")
        return rp

    def is_allowed(self, path) -> bool:
        rp = _real(path)
        if _inside(rp, self.skill_dir):
            return True
        if rp in self._granted:
            return True
        if _inside(rp, _real(self.local_dir)):
            try:
                self.check_user_path(rp, allow_dir=True)
                return True
            except OutOfScope:
                return False
        if _inside(rp, self.workdir):
            try:
                self.check_user_path(rp, allow_dir=False)
                return True
            except OutOfScope:
                return False
        return False

    def allow_document(self, path) -> Path:
        rp = self.check_user_path(path, allow_dir=False)
        self._granted.add(rp)
        return rp

    def check_out_dir(self, path) -> Path:
        rp = self.check_user_path(path, allow_dir=False)
        return rp

    def read_document(self, path) -> str:
        return read_text_normalized(self.allow_document(path))

    def read_domain_file(self, path) -> str:
        return self.read_document(path)

    def read_skill_file(self, rel) -> str:
        return read_text_normalized(self._check_under(self.skill_dir, rel))

    def read_local_file(self, rel) -> str:
        rp = self._check_under(self.local_dir, rel)
        self.check_user_path(rp, allow_dir=False)
        return read_text_normalized(rp)

    def write_user_text(self, path, content: str) -> Path:
        rp = self.check_user_path(path, allow_dir=False)
        return write_text_lf(rp, content)


# ------------------------------------------------------------------ TSV 辞書読み書き

def _sanitize_field(val: object, label: str) -> str:
    s = "" if val is None else str(val).strip()
    if any(c in s for c in "\t\r\n"):
        raise FormatError(f"{label} にタブや改行を含められません: {s!r}")
    return s


def read_dict(
    path,
    warnings: Optional[List[str]] = None,
    strict: bool = False,
) -> List[Dict[str, str]]:
    """12 列 TSV 辞書を読み込む。不正行があっても全体を落とさず warnings に集めてスキップする。"""
    p = Path(path)
    if not p.exists():
        return []
    text = read_text_normalized(p)
    lines = text.split("\n")
    if not lines or not lines[0].strip():
        return []
    header = lines[0].split("\t")
    if header != COLUMNS:
        msg = f"{p}: 1 行目の見出しが 12 列（{' '.join(COLUMNS)}）と異なります"
        if strict:
            raise FormatError(msg)
        if warnings is not None:
            warnings.append(msg)
        return []

    rows: List[Dict[str, str]] = []
    for no, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) != len(COLUMNS):
            msg = f"{p}:{no} 行目の列数が {len(fields)} 列です（12 列必要）。スキップしました。"
            if strict:
                raise FormatError(msg)
            if warnings is not None:
                warnings.append(msg)
            continue
        rec: Dict[str, str] = dict(zip(COLUMNS, fields))
        if not rec["term"].strip() or rec["value"] not in VALID_VALUES:
            msg = f"{p}:{no} 行目の term または value（{rec['value']!r}）が不正です。スキップしました。"
            if strict:
                raise FormatError(msg)
            if warnings is not None:
                warnings.append(msg)
            continue
        rec["_line"] = str(no)
        rows.append(rec)
    return rows


def write_dict_rows(path, rows: Sequence[Dict[str, str]]) -> Path:
    """12 列 TSV 辞書を UTF-8 LF で原子的に書き出す。"""
    out_lines = ["\t".join(COLUMNS)]
    for r in rows:
        out_lines.append("\t".join(_sanitize_field(r.get(c, ""), c) for c in COLUMNS))
    return write_text_lf(path, "\n".join(out_lines) + "\n")


def merge_layers(
    bundled: Iterable[Dict[str, str]],
    domain: Iterable[Dict[str, str]],
    user: Iterable[Dict[str, str]],
) -> List[Dict[str, str]]:
    """3 層の辞書を統合する（user > domain > bundled）。

    同じ形（／区切り）が上位層にあれば、上位層の status ごと勝ち、下位層は適用しない。
    最終的に status == 'active' の行だけを元の層順（bundled → domain → user）で返す。
    """
    layers = {"bundled": list(bundled), "domain": list(domain), "user": list(user)}
    claimed: Set[str] = set()
    kept: List[Dict[str, str]] = []
    for name in LAYER_ORDER:
        for row in layers[name]:
            forms = split_multi(row.get("term", "")) or [str(row.get("term", ""))]
            if any(f in claimed for f in forms):
                continue
            claimed.update(forms)
            if row.get("status", "active") == "active":
                kept.append(row)
    pos = {id(r): i for i, r in enumerate(layers["bundled"] + layers["domain"] + layers["user"])}
    return sorted(kept, key=lambda r: pos[id(r)])


def load_all_dicts(
    scope: Scope,
    domain_paths: Sequence[str] = (),
    warnings: Optional[List[str]] = None,
) -> Tuple[List[Dict[str, str]], Dict[str, List[Dict[str, str]]]]:
    """同梱・domain・user の全辞書を読み込み、統合済みの行と層別の生行を返す。"""
    w = warnings if warnings is not None else []
    bundled: List[Dict[str, str]] = []
    for name in DICT_FILES:
        p = scope.skill_dir / "dict" / name
        if p.exists():
            bundled.extend(read_dict(p, warnings=w))

    domain: List[Dict[str, str]] = []
    for dp in domain_paths:
        rp = scope.allow_document(dp)
        domain.extend(read_dict(rp, warnings=w))

    user: List[Dict[str, str]] = []
    user_dir = scope.local_dir / "dict"
    if user_dir.exists():
        for name in DICT_FILES:
            p = user_dir / name
            if p.exists():
                scope.check_user_path(p)
                user.extend(read_dict(p, warnings=w))

    merged = merge_layers(bundled, domain, user)
    return merged, {"bundled": bundled, "domain": domain, "user": user}


# ------------------------------------------------------------------ 軽量辞書 CRUD

def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _append_log(
    scope: Scope,
    action: str,
    row_id: str,
    term: str,
    value: str,
    layer: str,
    reason: str,
) -> Path:
    log_path = scope.local_dir / "dict" / LOG_NAME
    scope.check_user_path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        _now_iso(),
        _sanitize_field(action, "action"),
        _sanitize_field(row_id, "id"),
        _sanitize_field(term, "term"),
        _sanitize_field(value, "value"),
        _sanitize_field(layer, "layer"),
        _sanitize_field(reason, "reason"),
    ]
    line = "\t".join(fields) + "\n"
    if log_path.exists():
        existing = read_text_normalized(log_path)
        if existing and not existing.endswith("\n"):
            existing += "\n"
        content = existing + line
    else:
        content = "\t".join(LOG_COLUMNS) + "\n" + line
    return write_text_lf(log_path, content)


def _next_user_id(rows: Sequence[Dict[str, str]], prefix: str) -> str:
    pat = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
    mx = 0
    for r in rows:
        m = pat.match(str(r.get("id", "")))
        if m:
            mx = max(mx, int(m.group(1)))
    return f"{prefix}-{mx + 1:04d}"


def _clean_row_out(row: Dict[str, str]) -> Dict[str, str]:
    return {c: str(row.get(c, "")) for c in COLUMNS}


def _find_doc_hits(text: str, forms: Sequence[str]) -> Tuple[int, List[Dict[str, object]], List[str]]:
    """文書内で保護区間を除いてフォームの一致箇所・抜粋・語内一致警告を返す。"""
    analysis = mv.analyze_markdown(text)
    chars = list(text)
    for s, e, _ in analysis["protected_spans"]:
        for i in range(s, min(e, len(chars))):
            if chars[i] != "\n":
                chars[i] = "\ufffc"
    vis = "".join(chars)

    line_starts = [ln["start"] for ln in analysis["lines"]]

    def _line_no(pos: int) -> int:
        lo, hi = 0, len(line_starts)
        while lo < hi:
            mid = (lo + hi) // 2
            if line_starts[mid] <= pos:
                lo = mid + 1
            else:
                hi = mid
        return max(1, lo)

    def _word_char(ch: str) -> bool:
        if not ch or ch == "\ufffc":
            return False
        o = ord(ch)
        return (
            ch.isalnum()
            or 0x4E00 <= o <= 0x9FFF  # CJK
            or 0x30A0 <= o <= 0x30FF  # Katakana
        )

    snippets: List[Dict[str, object]] = []
    inner_warnings: List[str] = []
    total_hits = 0
    alnum_re = re.compile(r"^[A-Za-z0-9]+$")
    for form in forms:
        pos = vis.find(form)
        while pos != -1:
            end = pos + len(form)
            ok = True
            if alnum_re.match(form):
                if (pos > 0 and vis[pos - 1].isascii() and vis[pos - 1].isalnum()) or (
                    end < len(vis) and vis[end].isascii() and vis[end].isalnum()
                ):
                    ok = False
            if ok:
                total_hits += 1
                lno = _line_no(pos)
                ctx_s = max(0, pos - 16)
                ctx_e = min(len(text), end + 16)
                snippet = text[ctx_s:ctx_e].replace("\n", " ")
                if len(snippets) < 20:
                    snippets.append({"line": lno, "form": form, "snippet": snippet})
                # 漢字・カタカナ・英数字の語の内側に当たっていないか確認
                before_ch = text[pos - 1] if pos > 0 else ""
                after_ch = text[end] if end < len(text) else ""
                if (len(form) <= 2 and (_word_char(before_ch) or _word_char(after_ch))):
                    wmsg = f"L{lno}: 「{form}」が別の語の一部（{snippet}）に一致しています"
                    if len(inner_warnings) < 10:
                        inner_warnings.append(wmsg)
            pos = vis.find(form, pos + 1)
    return total_hits, snippets, inner_warnings


def preview_term(
    scope: Scope,
    term: str,
    value: str,
    replace: str = "",
    condition: str = "",
    doc_path: Optional[str] = None,
) -> Dict[str, object]:
    """辞書登録前の dry-run プレビュー。ファイルへは一切書き込まない。"""
    term_s = _sanitize_field(term, "term")
    value_s = _sanitize_field(value, "value")
    replace_s = _sanitize_field(replace, "replace")
    condition_s = _sanitize_field(condition, "condition")
    if not term_s:
        raise FormatError("term を指定してください。")
    if value_s not in VALID_VALUES:
        raise FormatError(f"value は {' / '.join(VALID_VALUES)} のいずれかです: {value_s}")

    forms = split_multi(term_s)
    dict_warnings: List[str] = []
    merged, layers = load_all_dicts(scope, warnings=dict_warnings)

    inner_warnings: List[str] = []
    for f in forms:
        if len(f) == 1:
            inner_warnings.append(f"1 文字の語「{f}」は別の語の内側で誤検出しやすいため注意が必要です。")

    if value_s == "normalized" and not replace_s:
        inner_warnings.append("value が normalized ですが --replace が空です。置き換え先を指定してください。")
    if value_s in ("restricted", "allowed") and replace_s:
        inner_warnings.append(f"value が {value_s} のときは通常 --replace は不要です。")

    # 既存辞書との重複・包含チェック
    shadows: List[Dict[str, str]] = []
    for layer_name in ("user", "bundled"):
        for r in layers[layer_name]:
            r_forms = split_multi(r.get("term", ""))
            if any(f in r_forms for f in forms):
                shadows.append({
                    "layer": layer_name,
                    "id": r.get("id", ""),
                    "term": r.get("term", ""),
                    "value": r.get("value", ""),
                    "replace": r.get("replace", ""),
                    "status": r.get("status", ""),
                })
            elif r.get("status", "active") == "active":
                for f in forms:
                    for rf in r_forms:
                        if f != rf and (f in rf or rf in f):
                            inner_warnings.append(
                                f"既存の語「{rf}」（{layer_name}/{r.get('id', '')}）と部分一致します。"
                            )
                            break

    hit_count: Optional[int] = None
    snippets: List[Dict[str, object]] = []
    if doc_path:
        doc_text = scope.read_document(doc_path)
        hit_count, snippets, doc_inner = _find_doc_hits(doc_text, forms)
        inner_warnings.extend(doc_inner)

    return {
        "action": "preview",
        "term": term_s,
        "forms": forms,
        "value": value_s,
        "replace": replace_s,
        "condition": condition_s,
        "hit_count": hit_count,
        "snippets": snippets,
        "shadows": shadows,
        "inner_word_warnings": list(dict.fromkeys(inner_warnings)),
        "dict_warnings": dict_warnings,
    }


def add_term(
    scope: Scope,
    term: str,
    value: str,
    replace: str = "",
    condition: str = "",
    level: Optional[str] = None,
    reason: str = "",
) -> Dict[str, object]:
    """user 層（iibun-local/dict/ng.tsv または allow.tsv）へ語を追加または更新し、log.tsv に記録する。"""
    term_s = _sanitize_field(term, "term")
    value_s = _sanitize_field(value, "value")
    replace_s = _sanitize_field(replace, "replace")
    condition_s = _sanitize_field(condition, "condition")
    reason_s = _sanitize_field(reason, "reason")
    if not term_s:
        raise FormatError("term を指定してください。")
    if value_s not in VALID_VALUES:
        raise FormatError(f"value は {' / '.join(VALID_VALUES)} のいずれかです: {value_s}")

    level_s = _sanitize_field(level, "level") if level is not None else DEFAULT_LEVEL[value_s]
    if level_s not in VALID_LEVELS:
        raise FormatError(f"level は 要修正 / 要確認 / 空 のいずれかです: {level_s}")
    if value_s == "allowed":
        level_s = ""

    user_dir = scope.local_dir / "dict"
    scope.check_user_path(user_dir, allow_dir=True)
    target_name = "allow.tsv" if value_s == "allowed" else "ng.tsv"
    other_name = "ng.tsv" if target_name == "allow.tsv" else "allow.tsv"
    prefix = "u-allow" if value_s == "allowed" else "u-ng"

    target_path = user_dir / target_name
    other_path = user_dir / other_name
    warnings: List[str] = []
    rows = read_dict(target_path, warnings=warnings)
    other_rows = read_dict(other_path, warnings=warnings)

    new_forms = set(split_multi(term_s))
    # 反対側のファイルに同一語の active 行があれば retired にする（整合性維持）
    other_changed = False
    for r in other_rows:
        if r.get("status") == "active" and (set(split_multi(r.get("term", ""))) & new_forms):
            r["status"] = "retired"
            other_changed = True
    if other_changed:
        write_dict_rows(other_path, other_rows)

    existing_idx = None
    for idx, r in enumerate(rows):
        if set(split_multi(r.get("term", ""))) == new_forms or r.get("term") == term_s:
            existing_idx = idx
            break

    if existing_idx is not None:
        row = dict(rows[existing_idx])
        row.update({
            "term": term_s,
            "value": value_s,
            "replace": replace_s,
            "level": level_s,
            "condition": condition_s,
            "unit": row.get("unit") or "body",
            "source": row.get("source") or "user",
            "layer": "user",
            "status": "active",
            "note": reason_s or row.get("note", ""),
        })
        rows[existing_idx] = row
        op = "update"
    else:
        row_id = _next_user_id(rows, prefix)
        row = {
            "id": row_id,
            "term": term_s,
            "value": value_s,
            "replace": replace_s,
            "level": level_s,
            "condition": condition_s,
            "unit": "body",
            "source": "user",
            "evidence": "",
            "layer": "user",
            "status": "active",
            "note": reason_s,
        }
        rows.append(row)
        op = "add"

    write_dict_rows(target_path, rows)
    log_path = _append_log(scope, op, row["id"], row["term"], row["value"], "user", reason_s)
    return {
        "status": "ok",
        "action": op,
        "file": str(target_path),
        "log_file": str(log_path),
        "row": _clean_row_out(row),
        "dict_warnings": warnings,
    }


def retire_term(scope: Scope, term: str, reason: str = "") -> Dict[str, object]:
    """語（または ID）を廃止する。user 層にあれば retired に更新、同梱層のみなら user 層に retired 上書き行を足す。"""
    target_key = _sanitize_field(term, "term")
    reason_s = _sanitize_field(reason, "reason")
    if not target_key:
        raise FormatError("廃止する term（または id）を指定してください。")

    target_forms = set(split_multi(target_key))
    user_dir = scope.local_dir / "dict"
    scope.check_user_path(user_dir, allow_dir=True)
    warnings: List[str] = []

    retired_rows: List[Dict[str, str]] = []
    # 1. user 層の既存行を探す
    for name in DICT_FILES:
        path = user_dir / name
        if not path.exists():
            continue
        rows = read_dict(path, warnings=warnings)
        changed = False
        for r in rows:
            r_forms = set(split_multi(r.get("term", "")))
            if r.get("status") == "active" and (r.get("id") == target_key or bool(r_forms & target_forms)):
                r["status"] = "retired"
                if reason_s:
                    r["note"] = reason_s
                retired_rows.append(_clean_row_out(r))
                changed = True
                _append_log(scope, "retire", r["id"], r["term"], r["value"], "user", reason_s)
        if changed:
            write_dict_rows(path, rows)

    if retired_rows:
        return {
            "status": "ok",
            "action": "retire",
            "source_layer": "user",
            "retired": retired_rows,
            "log_file": str(user_dir / LOG_NAME),
            "dict_warnings": warnings,
        }

    # 2. 同梱層に該当語があれば user 層に retired の上書き行を追加して無効化
    for name in DICT_FILES:
        bpath = scope.skill_dir / "dict" / name
        if not bpath.exists():
            continue
        brows = read_dict(bpath, warnings=warnings)
        matches = [
            r for r in brows
            if r.get("status", "active") == "active"
            and (r.get("id") == target_key or bool(set(split_multi(r.get("term", ""))) & target_forms))
        ]
        if matches:
            upath = user_dir / name
            urows = read_dict(upath, warnings=warnings)
            prefix = "u-allow" if name == "allow.tsv" else "u-ng"
            for bm in matches:
                uid = _next_user_id(urows, prefix)
                shadow = {
                    "id": uid,
                    "term": bm["term"],
                    "value": bm["value"],
                    "replace": "",
                    "level": bm.get("level", ""),
                    "condition": "",
                    "unit": bm.get("unit", "body"),
                    "source": "user",
                    "evidence": f"shadows:{bm['id']}",
                    "layer": "user",
                    "status": "retired",
                    "note": reason_s or f"同梱辞書 {bm['id']} を無効化",
                }
                urows.append(shadow)
                retired_rows.append(_clean_row_out(shadow))
                _append_log(scope, "retire_shadow", uid, shadow["term"], shadow["value"], "user", shadow["note"])
            write_dict_rows(upath, urows)

    if retired_rows:
        return {
            "status": "ok",
            "action": "retire",
            "source_layer": "bundled_shadowed",
            "retired": retired_rows,
            "log_file": str(user_dir / LOG_NAME),
            "dict_warnings": warnings,
        }

    return {
        "status": "not_found",
        "action": "retire",
        "term": target_key,
        "message": f"該当する有効な語が辞書に見つかりません: {target_key}",
        "dict_warnings": warnings,
    }


def list_dict(scope: Scope) -> Dict[str, object]:
    """同梱・user 層の件数サマリ、user 層の有効行、同梱行を上書きしている語を返す。"""
    warnings: List[str] = []
    merged, layers = load_all_dicts(scope, warnings=warnings)
    bundled = layers["bundled"]
    user = layers["user"]

    user_forms_status: Dict[str, str] = {}
    for r in user:
        for f in split_multi(r.get("term", "")):
            user_forms_status.setdefault(f, r.get("status", "active"))

    shadowed_bundled: List[Dict[str, str]] = []
    for br in bundled:
        if br.get("status", "active") != "active":
            continue
        b_forms = split_multi(br.get("term", ""))
        hit_statuses = [user_forms_status[f] for f in b_forms if f in user_forms_status]
        if hit_statuses:
            effect = "retired" if "retired" in hit_statuses and "active" not in hit_statuses else "overridden"
            shadowed_bundled.append({
                "id": br.get("id", ""),
                "term": br.get("term", ""),
                "value": br.get("value", ""),
                "effect": effect,
            })

    active_user = [_clean_row_out(r) for r in user if r.get("status") == "active"]
    retired_user = [_clean_row_out(r) for r in user if r.get("status") != "active"]
    bundled_active_count = sum(1 for r in bundled if r.get("status", "active") == "active")

    return {
        "counts": {
            "bundled_active": bundled_active_count,
            "user_active": len(active_user),
            "user_retired": len(retired_user),
            "effective_total": len(merged),
        },
        "user_rows": active_user,
        "retired_user_rows": retired_user,
        "shadowed_bundled": shadowed_bundled,
        "dict_warnings": warnings,
    }
