#!/usr/bin/env python3
"""iibun v2 機械検出エンジン（24 信号 + W-01 辞書 + M-03 形態素 = 計 26 検出器）。

特徴:
  - iibun_markdown.analyze_markdown(text) を _Doc.__init__ で 1 回だけ呼び、保護区間と構造を共有する。
  - 各 finding に 1 行の self-contained ガイダンス（why / how / keep）と action（fix / flag）・line（1 始まり）を同梱する。
  - D-04、M-03、表記ゆれ専用（normalized + 要確認）の W-01 は action='flag' として本文を変えずに返す。
  - style == 'proposal' のときは辞書の ng-0009（および）を自動除外する。

標準ライブラリのみで動作（SudachiPy は iibun_morph 経由で任意利用、Python 3.9+）。
"""
from __future__ import annotations

import bisect
import hashlib
import re
import unicodedata
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import iibun_morph as morph
import iibun_markdown as mv

MASK = "\ufffc"
Hit = Tuple[int, int, str, str]  # start, end, confidence, note
W01 = "W-01"
M03 = "M-03"
M03_LEVEL = "要確認"

# 24 コア信号の (level, action) メタデータ（D-04 は flag）
RULE_META: Dict[str, Tuple[str, str]] = {
    "P-01": ("要確認", "flag"),
    "P-02": ("要確認", "fix"),
    "P-03": ("要確認", "fix"),
    "P-05": ("要確認", "fix"),
    "P-06": ("要確認", "fix"),
    "P-07": ("要確認", "fix"),
    "P-08": ("要確認", "fix"),
    "P-09": ("要確認", "fix"),
    "S-01": ("要確認", "fix"),
    "S-02": ("要確認", "fix"),
    "S-04": ("要確認", "fix"),
    "S-09": ("要確認", "fix"),
    "D-02": ("要確認", "fix"),
    "D-04": ("要確認", "flag"),
    "C-03": ("要確認", "fix"),
    "M-01": ("要修正", "fix"),
    "M-02": ("要確認", "flag"),
    "M-05": ("要修正", "fix"),
    "M-06": ("要修正", "fix"),
    "M-07": ("要確認", "fix"),
    "M-08": ("要修正", "fix"),
    "M-09": ("要確認", "flag"),
    "M-10": ("要確認", "fix"),
    "W-07": ("要確認", "fix"),
    "W-08": ("要確認", "flag"),
    "W-11": ("要確認", "fix"),
    "L-01": ("要確認", "fix"),
    "L-02": ("要確認", "flag"),
    "M-12": ("要確認", "fix"),
    "M-13": ("要確認", "fix"),
}

# 全 26 検出器の 1 行ガイダンス（why / how / keep）
RULE_GUIDANCE: Dict[str, Dict[str, str]] = {
    "P-01": {
        "why": "予告の数と直後の項目数が合わないと、抜けか数え誤りかを読み手が判断できない。",
        "how": "本文は変えず、予告の数と項目数のどちらが正しいかを確認事項として示す。",
        "keep": "予告の数と項目数が一致しているとき、数を言わない予告。",
    },
    "P-02": {
        "why": "見出しで分かる構成の予告や途中の実況は、本題に届くのを遅らせる。",
        "how": "予告・実況の文を削り、本題から書き出す。予告文にしかない前提情報は次の文へ移す。",
        "keep": "長い手順書の冒頭で節の順を示す案内文。",
    },
    "P-03": {
        "why": "定型の問いかけや本文と同じ二択の結びは新しい情報を足さない。",
        "how": "定型の問いかけや重複した二択案内を削る。",
        "keep": "返信や回答を実際に求める本物の問いかけ。",
    },
    "P-05": {
        "why": "表の直後に同じ数字を言い直すと二重読みになり、新しい情報が見つからない。",
        "how": "表と同じ数値の言い直し文を削る。計測条件や表から言えない留保は残す。",
        "keep": "特に強調したい 1 つの数値を理由とともに述べる文。",
    },
    "P-06": {
        "why": "根拠なく読み手の心中を言い当てる書き出しは汎用的な導入に見える。",
        "how": "言い当ての文を削り、次の文から書き出す。原文にない場面は足さない。",
        "keep": "本文に調査結果など根拠がある読み手の傾向。",
    },
    "P-07": {
        "why": "箇条書きに太字ラベルやコロンが並ぶと二重読みになり、要点が埋もれる。",
        "how": "ラベルを外して自然な文にする。ラベルと説明の条件が違うときは太字だけ外し、文書全体でそろえる。",
        "keep": "日時・担当・設定値など項目名と値の対応表として機能する箇条書き。",
    },
    "P-08": {
        "why": "列挙の最後にまとめて「いずれも推測」と打ち消すと、読み手は最初から読み直すことになる。",
        "how": "推測であることを列挙の前の 1 文へ移す。列挙の中身や語は変えない。",
        "keep": "列挙前にすでに推測と明示され、上限を区切る留保の文。",
    },
    "P-09": {
        "why": "否定文の直後に「それでも」で反転して締めると、勧める根拠がぼやける。",
        "how": "留保の文と後ろの文を別段落に分けて「それでも」を外す。新しい理由は足さない。",
        "keep": "反転する具体的な事実の理由が同じ文に書かれている場合。",
    },
    "S-01": {
        "why": "同じ語の括弧言い換えを繰り返すと文の筋が途切れる。",
        "how": "初出の 1 回だけ括弧説明を残し、2 回目以降の重複した括弧を外す。",
        "keep": "初出の専門語の説明、数値や単位の括弧。",
    },
    "S-02": {
        "why": "内容を「〜したい方」の並びに言い換えるだけでは情報が増えない。",
        "how": "読み手像の並びを外し、目的を 1 つの条件句にまとめる。案内や依頼の文末は保つ。",
        "keep": "地域や資格など対象者を実際に絞る必要がある案内。",
    },
    "S-04": {
        "why": "誰も主張していない前提を立てる「単なる〜ではなく」は、遠回りな強調になりやすい。",
        "how": "対比が不要なら「単なる〜ではなく」を外し、後ろの主張を肯定文で直接述べる。",
        "keep": "実際にあった誤解や対立案を明示的に否定する文脈。",
    },
    "S-09": {
        "why": "1 段落に推量の文末が重なると、事実と見込みの境目がぼやける。",
        "how": "同じ確度の推量を 1 文にまとめて推量文末を 1 回にする。断定には変えない。",
        "keep": "推測ごとに異なる根拠が添えられている文。",
    },
    "D-02": {
        "why": "同じ但し書きを何度も繰り返すと読み飛ばされ、注意の重みが薄れる。",
        "how": "最初に必要な節に 1 回だけ残し、同趣旨の繰り返しを削る。",
        "keep": "節ごとに対象や条件が異なる但し書き。",
    },
    "D-04": {
        "why": "別の問いで同じ A/B 記号を使い回すと、回答時にどの問いの選択肢か特定できない。",
        "how": "本文は変えず、問いごとに選択肢記号を区別するか書き手に確認する。",
        "keep": "文書内で選択肢の組が 1 組だけのとき。",
    },
    "C-03": {
        "why": "主体のない「必要がある」は誰の作業かを読み手が判断できない。",
        "how": "前後の文に作業主体があれば主語に補う。本文に主体がなければ推測せず確認事項へ回す。",
        "keep": "読み手全員が主体になる規則・利用条件の文。",
    },
    "M-01": {
        "why": "全角スペースや罫線文字で組んだ表は表示環境で列が崩れる。",
        "how": "数値や内容を保ったまま Markdown の表または箇条書きへ整える。",
        "keep": "コードブロックや引用内の図表。",
    },
    "M-02": {
        "why": "# 見出しと【】・■ が混在すると見出しの階層関係が分かりにくい。",
        "how": "本文は変えず、見出し記号の混在を書き手に確認する。",
        "keep": "メルマガで件名の【】と本文の■がそれぞれ 1 階層にそろっているとき。",
    },
    "M-03": {
        "why": "形式名詞や補助動詞を漢字のままにすると目が止まり、要点の語が埋もれる。",
        "how": "本文は変えず、かなに開ける表記候補として確認事項へ回す。",
        "keep": "物や場所など実質的な意味の漢字、固有名、引用内の表記。",
    },
    "M-05": {
        "why": "句点のある段落や項目で最後の文だけ句点が抜けると文末の区切りが揺れる。",
        "how": "句点を含む段落・項目の末尾に「。」を補う。",
        "keep": "見出し、句点のない名詞だけの項目、閉じ括弧やコロンで終わる文。",
    },
    "M-06": {
        "why": "絵文字は表示環境で崩れやすく、業務文書のトーンとも合いにくい。",
        "how": "絵文字を外す。文の区切りを兼ねていた場合は句点を補う。",
        "keep": "✓・☆・※・■・①・矢印などの記号、コードや引用内。",
    },
    "M-07": {
        "why": "ダッシュは言い換え・補足・言いさしの区別が曖昧になりやすい。",
        "how": "意味が 1 通りに決まるときだけ句読点・助詞・2 文へ整える。決まらなければ残す。",
        "keep": "区切り線、表の空欄記号、引用・コード内、随筆の意図的な言いさし。",
    },
    "M-08": {
        "why": "** の内側が記号で外側が文字だと CommonMark で太字として描画されない。",
        "how": "記号を ** の外へ出すか、** の外側に半角空白を入れて表示される形に直す。",
        "keep": "正しく太字として描画される箇所。",
    },
    "M-09": {
        "why": "太字が多すぎると本当に強調したい箇所が見分けにくくなる。",
        "how": "本文は変えず、太字の多用を書き手に確認する。",
        "keep": "項目ラベルと値が並ぶ議事録やスライド資料。",
    },
    "M-10": {
        "why": "行末の装飾コロンは文を閉じずに止めてしまう。",
        "how": "装飾のコロンを外し、文なら句点で閉じる。見出し末のコロンは外す。",
        "keep": "「日時: 10時」のようなラベルと値、短いラベル行、URL・コード内。",
    },
    "W-01": {
        "why": "辞書に登録された語は、条件に当たる用法で読み手に誤解や冗長さを生みやすい。",
        "how": "辞書の置き換え先や条件に従う。restricted は文脈に合う具体的な語を選び、合わなければ直さない。",
        "keep": "許可リストの語の内側、辞書の「直さない」条件に当たる用法。",
    },
    "W-07": {
        "why": "チャット返答の定型や AI への指示が残っていると、文書の本来の読み手と噛み合わない。",
        "how": "チャット返答の挨拶・申し出・トーン指示の文を削る。",
        "keep": "チャット返信そのものを推敲するとき、読み手への実際の申し出。",
    },
    "W-08": {
        "why": "〇〇や XXX のような仮置きが残ると未確定なのか記入漏れか判断できない。",
        "how": "本文は変えず、確定値を入れる必要がある点として確認事項へ回す。",
        "keep": "引用内の伏せ字、例示や意図したテンプレートの仮置き。",
    },
    "W-11": {
        "why": "英語慣用句の逐語直訳や語尾欠落の短縮漢語は、日本語として意味が通りにくい。",
        "how": "候補の定着語（バックグラウンド実行・影響範囲・妥当性・認識が揃っている等）へ文脈に合わせて直す。",
        "keep": "引用内、意図した比喩表現、固有名詞。",
    },
    "L-01": {
        "why": "「の」が 3 回以上続くと修飾の係り先が追いにくくなり、読解負荷が上がる。",
        "how": "意味を変えずに「〜にある」「〜による」「〜に紐づく」など動詞や別の助詞でほどく。",
        "keep": "固有名詞・正式名称・自然な慣用句で「の」が重なる場合。",
    },
    "L-02": {
        "why": "漢字が 6 文字以上連続すると視覚的な詰まりが生じ、語の意味の切れ目が分かりにくい。",
        "how": "助詞を落とした詰め込み漢語なら助詞でほどく。正式名称・固有名詞・定着した複合語は直さない。",
        "keep": "社名・部署名・法令名・サービス名などの固有名詞や定着複合語。",
    },
    "M-12": {
        "why": "スライドの見出しや 1 行箇条は一目で読むため、間を作るだけの読点があると視線が止まる。",
        "how": "文頭のつなぎ語や短い主題・目的語の直後の読点だけを外す。",
        "keep": "逆接・条件・理由・並列・短い時の句・カギ括弧内・誤読防止の読点。",
    },
    "M-13": {
        "why": "AI が書いた台詞はほぼすべて末尾に「。」が付き、脚本・台本として不自然になりやすい。",
        "how": "台詞の末尾にある「。」だけを外す。台詞途中の文間の「。」とト書き・地の文の「。」は残す。",
        "keep": "音読教材や出版規定などで句点を打つ指定があるとき、書き手が意図して選んでいるとき。",
    },
}

# proposal スタイルで自動除外する辞書 ID
STYLE_DISABLED_DICT_IDS: Dict[str, Tuple[str, ...]] = {
    "proposal": ("ng-0009",),
}


# ------------------------------------------------------------------ 保護区間

def _clip_bare_url(text: str, start: int, end: int) -> int:
    """URL の直後に日本語が続く場合、非 ASCII 文字の手前で切る。"""
    for i in range(start, end):
        if ord(text[i]) > 127:
            return i
    return end


def protected_spans(
    text: str,
    fixed_phrases: Iterable[str] = (),
    analysis: Optional[Dict] = None,
) -> List[Tuple[int, int, str]]:
    """保護区間（コード・URL・引用・固定文言）を返す。analysis を渡せば再解析を避ける。"""
    if analysis is None:
        analysis = mv.analyze_markdown(text)
    spans: List[Tuple[int, int, str]] = []
    for s, e, kind in analysis["protected_spans"]:
        if kind == "bare_url":
            e = _clip_bare_url(text, s, e)
        spans.append((s, e, kind))
    for line in analysis["lines"]:
        if line["kind"] == "quote" and line["content"]:
            spans.append((line["content_start"], line["content_start"] + len(line["content"]), "quote"))
    for phrase in fixed_phrases:
        if not phrase:
            continue
        pos = text.find(phrase)
        while pos != -1:
            spans.append((pos, pos + len(phrase), "fixed"))
            pos = text.find(phrase, pos + len(phrase))
    return sorted(spans)


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ 文書の構造

_ITEM_START = re.compile(r"^\s*(?:[-+*]|\d{1,9}[.)])(?:\s+|$)")
_SENT_END = re.compile(r"[。！？!?]+[」』）)]*")
_MERGE_KINDS = ("list", "table", "quote", "code")
_RUN_KINDS = ("paragraph", "heading", "list", "table", "quote", "code", "frontmatter")


class _Doc:
    def __init__(self, text: str, fixed_phrases: Iterable[str] = ()):
        self.text = text
        # パフォーマンス修正: analyze_markdown は 1 回だけ呼ぶ
        self.analysis = mv.analyze_markdown(text)
        self.spans = protected_spans(text, fixed_phrases, analysis=self.analysis)
        chars = list(text)
        for s, e, _ in self.spans:
            for i in range(s, min(e, len(chars))):
                if chars[i] != "\n":
                    chars[i] = MASK
        self.vis = "".join(chars)
        self.lines = []
        for ln in self.analysis["lines"]:
            d = dict(ln)
            d["end"] = ln["start"] + len(ln["raw"])
            self.lines.append(d)
        self._line_starts = [ln["start"] for ln in self.lines]
        self.runs = self._build_runs(self.analysis["blocks"])

    def _build_runs(self, blocks) -> List[Dict]:
        runs: List[Dict] = []
        for b in blocks:
            kind = b["kind"] if b["kind"] in _RUN_KINDS else "other"
            lines = [self.lines[ln["line"] - 1] for ln in b["lines"]]
            last = runs[-1] if runs else None
            if (
                last is not None
                and kind == last["kind"]
                and kind in _MERGE_KINDS
                and lines[0]["line"] == last["lines"][-1]["line"] + 1
            ):
                last["lines"].extend(lines)
            else:
                runs.append({"kind": kind, "lines": lines})
        for r in runs:
            r["start"] = r["lines"][0]["content_start"]
            r["end"] = r["lines"][-1]["end"]
        return runs

    def line_at(self, pos: int) -> Optional[Dict]:
        i = bisect.bisect_right(self._line_starts, pos) - 1
        return self.lines[i] if 0 <= i < len(self.lines) else None

    def line_number(self, pos: int) -> int:
        ln = self.line_at(pos)
        return int(ln["line"]) if ln is not None else 1

    def sentences(self, start: int, end: int) -> List[Tuple[int, int]]:
        out: List[Tuple[int, int]] = []
        pos = start
        for m in _SENT_END.finditer(self.vis, start, end):
            out.append((pos, m.end()))
            pos = m.end()
        if pos < end:
            out.append((pos, end))
        res = []
        for a, b in out:
            while a < b and self.vis[a].isspace():
                a += 1
            while b > a and self.vis[b - 1].isspace():
                b -= 1
            if a < b:
                res.append((a, b))
        return res

    def items(self, run: Dict) -> List[Tuple[int, int]]:
        items: List[List[int]] = []
        for ln in run["lines"]:
            if _ITEM_START.match(ln["raw"]) or not items:
                items.append([ln["content_start"], ln["end"]])
            else:
                items[-1][1] = ln["end"]
        return [(a, b) for a, b in items]

    def paragraph_runs(self) -> List[Tuple[int, Dict]]:
        return [(i, r) for i, r in enumerate(self.runs) if r["kind"] == "paragraph"]

    def next_run(self, i: int) -> Optional[Dict]:
        return self.runs[i + 1] if i + 1 < len(self.runs) else None

    def prev_run(self, i: int) -> Optional[Dict]:
        return self.runs[i - 1] if i > 0 else None

    def text_units(self) -> List[Tuple[int, int]]:
        out: List[Tuple[int, int]] = []
        for r in self.runs:
            if r["kind"] == "paragraph":
                out.extend(self.sentences(r["start"], r["end"]))
            elif r["kind"] == "list":
                for a, b in self.items(r):
                    out.extend(self.sentences(a, b))
        return out


# ------------------------------------------------------------------ 24 コア信号関数

_KANSUJI = {c: i for i, c in enumerate("一二三四五六七八九十", start=1)}
_P01_COUNT = re.compile(r"(?:次の|以下の)\s*([0-9０-９]+|[一二三四五六七八九十])\s*(?:点|つ|項目|ステップ|段階|手順)")


def sig_p01(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for i, run in doc.paragraph_runs():
        nxt = doc.next_run(i)
        if not nxt or nxt["kind"] != "list":
            continue
        n_items = sum(1 for ln in nxt["lines"] if _ITEM_START.match(ln["raw"]) and not ln["raw"][:1].isspace())
        for a, b in doc.sentences(run["start"], run["end"]):
            m = _P01_COUNT.search(doc.vis, a, b)
            if not m:
                continue
            g = unicodedata.normalize("NFKC", m.group(1))
            want = int(g) if g.isdigit() else _KANSUJI[g]
            if want != n_items:
                out.append((a, b, "high", f"予告の数（{want}）と、直後の箇条書きの項目の数（{n_items}）が合わない"))
    return out


_P02_LEAD = re.compile(
    r"この(?:記事|ページ|資料|文書|メール|章|節)では|ここでは|"
    r"を(?:ご)?(?:紹介|解説|説明)(?:します|いたします|していきます)|順に(?:書き|説明し|紹介し)ます"
)
_NARRATE = re.compile(
    r"^(?:次に|続いて|ここからは)[、,]?[^。\n]{0,40}(?:見ていきます|見ていきましょう|説明していきます|紹介していきます)|"
    r"^ここまで[、,]?[^。\n]{0,40}(?:見てきました|説明してきました|確認してきました)"
)


def sig_p02(doc: _Doc) -> List[Hit]:
    paras = doc.paragraph_runs()
    first = paras[0][0] if paras else -1
    out: List[Hit] = []
    for i, run in paras:
        prev = doc.prev_run(i)
        if not (i == first or (prev is not None and prev["kind"] == "heading")):
            continue
        for a, b in doc.sentences(run["start"], run["end"]):
            if _P02_LEAD.search(doc.vis, a, b):
                out.append((a, b, "medium", "冒頭の進め方の予告"))
    seen = {(a, b) for a, b, _c, _n in out}
    for _i, run in paras:
        for a, b in doc.sentences(run["start"], run["end"])[:1]:
            if (a, b) not in seen and _NARRATE.search(doc.vis[a:b]):
                out.append((a, b, "medium", "途中の進め方の実況"))
    return out


_P03_PAT = re.compile(r"いかがでしょうか|方は[^。\n]{0,40}へ[、,][^。\n]{0,40}方は[^。\n]{0,40}へ")


def sig_p03(doc: _Doc) -> List[Hit]:
    paras = doc.paragraph_runs()
    if not paras:
        return []
    run = paras[-1][1]
    return [
        (a, b, "medium", "最後の段落の結びの定型")
        for a, b in doc.sentences(run["start"], run["end"])
        if _P03_PAT.search(doc.vis, a, b)
    ]


_NUM = re.compile(r"\d+(?:[.,]\d+)*")
_TABLE_SEP = re.compile(r"^[\s|:\-]*$")


def _numbers(s: str) -> List[str]:
    return [m.group(0).replace(",", "") for m in _NUM.finditer(unicodedata.normalize("NFKC", s))]


def sig_p05(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for i, run in enumerate(doc.runs):
        nxt = doc.next_run(i)
        if run["kind"] != "table" or not nxt or nxt["kind"] != "paragraph":
            continue
        table_vals = set()
        for ln in run["lines"]:
            row = doc.vis[ln["content_start"]:ln["end"]]
            if not _TABLE_SEP.match(row):
                table_vals.update(_numbers(row))
        sents = doc.sentences(nxt["start"], nxt["end"])
        per = [(a, b, [n for n in _numbers(doc.vis[a:b]) if n in table_vals]) for a, b in sents]
        distinct = {n for _, _, ns in per for n in ns}
        if len(distinct) < 2:
            continue
        for a, b, ns in per:
            if ns:
                conf = "high" if len(set(ns)) >= 2 else "medium"
                out.append((a, b, conf, "表の数値の言い直し: " + "・".join(sorted(set(ns)))))
    return out


_P06_PAT = re.compile(r"(?:多い|少なくない)のではないでしょうか|多いはずです")


def sig_p06(doc: _Doc) -> List[Hit]:
    paras = doc.paragraph_runs()
    if not paras:
        return []
    run = paras[0][1]
    return [
        (a, b, "medium", "読み手の心中を言い当てる書き出し")
        for a, b in doc.sentences(run["start"], run["end"])
        if _P06_PAT.search(doc.vis, a, b)
    ]


_LABEL = re.compile(r"^(?:(?:\*\*|__)[^*_\n]{1,30}(?:\*\*|__)|[^\s：:。、！？]{1,15}[：:](?![0-9０-９]))")


def sig_p07(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for run in doc.runs:
        if run["kind"] != "list":
            continue
        items = doc.items(run)
        if len(items) < 2:
            continue
        labeled = [it for it in items if _LABEL.match(doc.vis[it[0]:it[1]])]
        if len(labeled) * 2 > len(items):
            out.append((items[0][0], items[-1][1], "medium", f"項目 {len(items)} 件中 {len(labeled)} 件がラベル始まり"))
    return out


_P08_PAT = re.compile(r"いずれも[^。\n]{0,20}(?:推測|断定)")


def sig_p08(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for i, run in doc.paragraph_runs():
        prev = doc.prev_run(i)
        for k, (a, b) in enumerate(doc.sentences(run["start"], run["end"])):
            if not _P08_PAT.search(doc.vis, a, b):
                continue
            if (k == 0 and prev is not None and prev["kind"] == "list") or k >= 2:
                out.append((a, b, "medium", "推測を並べた直後の一括の打ち消し"))
    return out


_NEG_END = re.compile(r"(?:ません(?:でした)?|ない(?:です)?|なかった)$")


def sig_p09(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for _, run in doc.paragraph_runs():
        sents = doc.sentences(run["start"], run["end"])
        for k in range(1, len(sents)):
            pa, pb = sents[k - 1]
            a, b = sents[k]
            prev_text = doc.vis[pa:pb].rstrip("。！？!? 」』）)")
            if _NEG_END.search(prev_text) and doc.vis.startswith("それでも", a):
                out.append((a, b, "medium", "否定文の直後に反転して締める"))
    return out


_PAREN = re.compile(r"([ぁ-んァ-ヶー一-龥A-Za-z0-9]{2,20})[（(]([^（）()\n]{1,20})[）)]")
_ONLY_NUM = re.compile(r"^[0-9０-９.,%％年月日]+$")


def _same(a: str, b: str) -> bool:
    return len(a) >= 2 and len(b) >= 2 and (a.endswith(b) or b.endswith(a))


def sig_s01(doc: _Doc) -> List[Hit]:
    found = []
    for m in _PAREN.finditer(doc.vis):
        x, y = m.group(1), m.group(2)
        if _ONLY_NUM.match(y) or MASK in x or MASK in y:
            continue
        found.append((x, y, m.start(2) - 1, m.end()))
    out: List[Hit] = []
    for j, (x2, y2, s2, e2) in enumerate(found):
        for (x1, y1, _, _) in found[:j]:
            if (_same(y1, y2) and _same(x1, x2)) or (_same(x2, y1) and _same(y2, x1)):
                out.append((s2, e2, "medium", f"{x2}（{y2}）の言い換えが 2 回目以降"))
                break
    return out


def sig_s02(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for a, b in doc.text_units():
        n = len(re.findall("たい方", doc.vis[a:b]))
        if n >= 2:
            out.append((a, b, "medium", f"読み手像への言い換えが 1 文に {n} 回"))
    return out


_GUESS_END = re.compile(r"(?:考えられ(?:ます|る)|かもしれ(?:ません|ない)|可能性(?:が|も)(?:あります|ある))$")


def sig_s09(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for _, run in doc.paragraph_runs():
        hits = [
            (a, b)
            for a, b in doc.sentences(run["start"], run["end"])
            if _GUESS_END.search(doc.vis[a:b].rstrip("。！？!? 」』）)"))
        ]
        if len(hits) >= 3:
            out.extend((a, b, "medium", f"1 段落に推量の文末が {len(hits)} 文") for a, b in hits)
    return out


_TOKEN = re.compile(r"[一-龥々]{2,}|[ァ-ヶー]{3,}|[A-Za-z0-9]{3,}")
_CAVEAT_START = re.compile(r"^(?:ただし|なお|但し)")


def sig_d02(doc: _Doc) -> List[Hit]:
    sents = [
        (a, b)
        for a, b in doc.text_units()
        if _CAVEAT_START.match(doc.vis[a:b]) or "ではありません" in doc.vis[a:b]
    ]
    by_token: Dict[str, List[int]] = {}
    for idx, (a, b) in enumerate(sents):
        for tok in set(_TOKEN.findall(doc.vis[a:b])):
            by_token.setdefault(tok, []).append(idx)
    flagged: Dict[int, List[str]] = {}
    for tok, idxs in by_token.items():
        if len(idxs) >= 3:
            for k in idxs:
                flagged.setdefault(k, []).append(tok)
    return [
        (sents[k][0], sents[k][1], "medium", "同じ語の但し書きが 3 文以上: " + "・".join(sorted(toks)))
        for k, toks in sorted(flagged.items())
    ]


_OPT_LINE = re.compile(r"^[（(]?([A-D])[）).．:：、\s]|^([A-D])案|^選択肢\s*([A-D])")
_OPT_INLINE = re.compile(r"(?:[（(]A[）)]|A案|選択肢A)[^\n]{0,80}?(?:[（(]B[）)]|B案|選択肢B)")


def sig_d04(doc: _Doc) -> List[Hit]:
    sets: List[Tuple[int, int, str]] = []
    seq: List[Dict] = []

    def flush():
        if len(seq) >= 2:
            sets.append((seq[0]["content_start"], seq[-1]["end"], "行頭の選択肢"))
        seq.clear()

    for ln in doc.lines:
        if ln["kind"] not in ("paragraph", "list"):
            flush()
            continue
        label = None
        m = _OPT_LINE.match(unicodedata.normalize("NFKC", doc.vis[ln["content_start"]:ln["end"]]))
        if m:
            label = next(g for g in m.groups() if g)
        nxt_label = chr(ord("A") + len(seq))
        if label == nxt_label and (not seq or ln["line"] == seq[-1]["line"] + 1):
            seq.append(ln)
        else:
            flush()
            if label == "A":
                seq.append(ln)
    flush()
    for a, b in doc.text_units():
        if _OPT_INLINE.search(unicodedata.normalize("NFKC", doc.vis[a:b])):
            sets.append((a, b, "文中の選択肢"))
    sets.sort()
    return [(a, b, "medium", f"{kind}の記号を使い回す（{k + 1} 組目）") for k, (a, b, kind) in enumerate(sets) if k >= 1]


_NEED = re.compile(r"必要が(?:あります|ある)")


def sig_c03(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for a, b in doc.text_units():
        s = doc.vis[a:b]
        m = _NEED.search(s)
        if m and not re.search(r"[がは]", s[:m.start()] + s[m.end():]):
            out.append((a, b, "medium", "主体のない「必要がある」"))
    return out


_RULED = re.compile(r"　{2,}|[─-╿]|｜[^｜\n]*｜")


def sig_m01(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    run: List[Dict] = []

    def flush():
        if len(run) >= 3:
            out.append((run[0]["content_start"], run[-1]["end"], "high", f"全角スペース・罫線の行が {len(run)} 行続く"))
        run.clear()

    for ln in doc.lines:
        ok = (
            ln["kind"] not in ("blank", "code", "frontmatter", "heading")
            and _RULED.search(doc.vis[ln["content_start"]:ln["end"]]) is not None
        )
        if ok and (not run or ln["line"] == run[-1]["line"] + 1):
            run.append(ln)
        else:
            flush()
            if ok:
                run.append(ln)
    flush()
    return out


_SYM_LEAD = re.compile(r"^\s*(?:■|【)|^(?:件名|Subject)[:：].*[■【]")


def sig_m02(doc: _Doc) -> List[Hit]:
    has_hash = any(ln["kind"] == "heading" for ln in doc.lines)
    if not has_hash:
        return []
    out: List[Hit] = []
    for ln in doc.lines:
        row = doc.vis[ln["content_start"]:ln["end"]]
        if ln["kind"] == "heading" and re.search(r"[■【]", row):
            out.append((ln["content_start"], ln["end"], "medium", "# の見出しの中に記号の見出し"))
        elif ln["kind"] == "paragraph" and _SYM_LEAD.match(row):
            out.append((ln["content_start"], ln["end"], "medium", "記号の見出しと # の見出しが混在"))
    return out


_CLOSE_OK = re.compile(r"[。！？!?」』）)］】\]：:]$")
_ADDRESSEE_OK = re.compile(r"(?:さま|様|さん|殿|御中|各位|先生)$")


def sig_m05(doc: _Doc) -> List[Hit]:
    units: List[Tuple[int, int]] = []
    for r in doc.runs:
        if r["kind"] == "paragraph":
            units.append((r["start"], r["end"]))
        elif r["kind"] == "list":
            units.extend(doc.items(r))
    out: List[Hit] = []
    for a, b in units:
        body = doc.vis[a:b].rstrip()
        if "。" not in body or MASK in body[-1:]:
            continue
        last = doc.sentences(a, b)[-1]
        tail = doc.vis[last[0]:last[1]].rstrip()
        if tail and not _CLOSE_OK.search(tail) and not _ADDRESSEE_OK.search(tail):
            out.append((last[0], last[1], "high", "最後の文に句点が無い"))
    return out


_EMOJI_BASE = "(?:[\U0001F000-\U0001FAFF]|[\u2600-\u27bf\u2b00-\u2bff]\ufe0f|[\u2705\u2728\u274c\u2753\u2757\u2b50\u26a1\u26a0])"
_EMOJI = re.compile(
    _EMOJI_BASE + "\ufe0f?[\U0001F3FB-\U0001F3FF]?(?:\u200d" + _EMOJI_BASE + "\ufe0f?[\U0001F3FB-\U0001F3FF]?)*"
)
_DASH = re.compile("[—―─━]+")
_RULE_LINE = re.compile(r"^[\s—―─━\-=_*]+$")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_CHAT_REPLY = re.compile(
    r"ご質問(?:いただき)?ありがとうございます|おっしゃる(?:通り|とおり)です|承知(?:いたし|し)ました|"
    r"必要(?:であれ|があれ)?ば、?(?:次に|続けて|さらに)|ご希望があれば|お気軽にお(?:申し付け|知らせ)ください"
)
_CHAT_PROMPT = re.compile(
    r"を知りたいですか[？?]|一般論ではなく|(?:カジュアル|フォーマル|やわらか)な(?:トーン|口調|文体)で"
)
_CHAT = re.compile(_CHAT_REPLY.pattern + "|" + _CHAT_PROMPT.pattern)
_PLACEHOLDER = re.compile(r"[〇○]{2,}|[XＸ]{3,}|【要確認】|\[ここに[^\]\n]{0,30}\]|［ここに[^］\n]{0,30}］")


def _punct(ch: str) -> bool:
    return unicodedata.category(ch)[0] in ("P", "S")


def sig_m06(doc: _Doc) -> List[Hit]:
    return [(m.start(), m.end(), "high", "絵文字") for m in _EMOJI.finditer(doc.vis) if MASK not in m.group(0)]


def sig_m07(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for r in doc.runs:
        if r["kind"] not in ("paragraph", "list", "heading"):
            continue
        for ln in r["lines"]:
            raw = doc.vis[ln["start"]:ln["end"]]
            if _RULE_LINE.match(raw or "-"):
                continue
            for m in _DASH.finditer(doc.vis, ln["start"], ln["end"]):
                out.append((m.start(), m.end(), "high", "ダッシュ"))
    return out


def _bolds(doc: _Doc) -> List[Tuple[int, int]]:
    out = []
    for r in doc.runs:
        if r["kind"] in ("code", "frontmatter", "table"):
            continue
        for ln in r["lines"]:
            out.extend((m.start(), m.end()) for m in _BOLD.finditer(doc.vis, ln["start"], ln["end"]))
    return out


def sig_m08(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    t = doc.vis
    for s, e in _bolds(doc):
        before = t[s - 1] if s > 0 else " "
        after = t[e] if e < len(t) else " "
        open_bad = _punct(t[s + 2]) and not before.isspace() and not _punct(before)
        close_bad = _punct(t[e - 3]) and not after.isspace() and not _punct(after)
        if open_bad or close_bad:
            out.append((s, e, "high", "太字として表示されない書き方（** の内側が記号で、外側が文字）"))
    return out


def sig_m09(doc: _Doc) -> List[Hit]:
    bolds = _bolds(doc)
    chars = sum(
        1
        for r in doc.runs
        if r["kind"] in ("paragraph", "list")
        for ch in doc.vis[r["start"]:r["end"]]
        if not ch.isspace() and ch not in "*#-" and ch != MASK
    )
    if chars <= 300 or not bolds or len(bolds) * 1000 / chars <= 3.0:
        return []
    s, e = bolds[0]
    return [(s, e, "high", f"太字が {len(bolds)} 個（{chars} 字。1,000 字あたり {len(bolds) * 1000 / chars:.1f} 個）")]


def sig_m10(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for r in doc.runs:
        if r["kind"] not in ("paragraph", "list", "heading"):
            continue
        for ln in r["lines"]:
            raw = doc.vis[ln["start"]:ln["end"]].rstrip()
            if not raw or raw[-1] not in "：:" or re.fullmatch(r":{3,}", raw.strip()) or len(raw) < 2 or raw[-2] == MASK:
                continue
            if r["kind"] == "paragraph" and len(raw.strip()) <= 5:
                continue
            p = ln["start"] + len(raw) - 1
            out.append((p, p + 1, "high", "行末のコロン"))
    return out


def sig_w07(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for a, b in doc.text_units():
        if _CHAT.search(doc.vis, a, b):
            out.append((a, b, "medium", "チャットの返答の名残か、AI への指示の残り"))
    return out


def sig_w08(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for a, b in doc.text_units():
        out.extend(
            (m.start(), m.end(), "high", "仮置きの文字（入れる値が原文に無ければ埋めない）")
            for m in _PLACEHOLDER.finditer(doc.vis, a, b)
            if MASK not in m.group(0)
        )
    return out


_NO_CHAIN = re.compile(r"[^\s、。！？!?()（）「」『』\[\]：:｜|]{1,12}の[^\s、。！？!?()（）「」『』\[\]：:｜|]{1,12}の[^\s、。！？!?()（）「」『』\[\]：:｜|]{1,12}の")
_KANJI_RUN = re.compile(r"[一-龥々]{6,}")
_STRAWMAN_TANNARU = re.compile(r"単なる[^。\n]{1,20}では?なく")

_W11_CALQUES: Tuple[Tuple[re.Pattern, str], ...] = (
    (
        re.compile(r"背景(?:実行|ジョブ|タスク)|背景で(?:実行|走|回|待機|動)"),
        "バックグラウンド実行 / バックグラウンドジョブ",
    ),
    (
        re.compile(r"根因|偽緑|契約ドリフト|再試(?![行験])"),
        "根本原因 / 偽陽性パス / 仕様乖離 / リトライ",
    ),
    (
        re.compile(r"作業[木枝]|作業\s*tree"),
        "worktree / 作業ブランチ",
    ),
    (
        re.compile(
            r"(?<!不)妥当を|(?<!不)一貫[がを]|実効を|網羅[がを]|可用を|優先が(?:高|低)|"
            r"難易[がを]|透明を|属人を|冗長を|(?<!不)整合を(?:確認|保|検証|取|維持|チェック)"
        ),
        "妥当性 / 一貫性 / 実効性 / 網羅性 / 可用性 / 優先度 / 難易度 / 透明性 / 属人化 / 冗長化 / 整合性",
    ),
    (
        re.compile(
            r"(?:設定|ファイル|コード|モジュール|コンポーネント|クラス|関数|定義|ロジック)[^。\n]{0,12}住んでい|"
            r"箱から出してすぐ|ボンネットの下で|爆風半径|煙テスト|正気(?:チェック|確認)|"
            r"死んだコード|幸福な道|熱い再読み込み|冷たい起動|冷起動テスト|魔法の数字|"
            r"不透明な(?:トークン|識別子|ID)"
        ),
        "配置されている / デフォルトで / 内部では / 影響範囲 / スモークテスト / デッドコード / オペークトークン",
    ),
    (
        re.compile(
            r"同じページにい|ループを(?:閉じ|入れ)|ライブにな(?:る|り|っ)|決定を作|違いを作|"
            r"質問を持|インパクトを持|針を動か|(?:スキーマ|データ|設定|イベント)に駆動され|"
            r"(?<!設計)(?<!期待)(?<!仕様)透明に(?:行|処理|扱|切)|"
            r"(?:案|選択肢|提案|議題|条件)[^。\n]{0,10}テーブルの?(?:上にあ|に乗っ)|"
            r"(?:チーム|担当|組織|サービス|部門)[^。\n]{0,8}所有権を持"
        ),
        "認識が揃っている / フィードバックを完結させる / 公開される / 決定する / 透過的に処理 / 責任を持つ",
    ),
    (
        re.compile(r"回帰が(?:発生|出)|回帰を起こ|(?:端|隅)のケース|空回し|計器盤|単調に増えて"),
        "リグレッション / エッジケース / ドライラン / ダッシュボード / 単調増加",
    ),
)


def sig_s04(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for a, b in doc.text_units():
        for m in _STRAWMAN_TANNARU.finditer(doc.vis, a, b):
            if MASK not in m.group(0):
                out.append((m.start(), m.end(), "medium", "「単なる〜ではなく」の否定対比（対比が不要なら肯定文で直接述べる）"))
    return out


def sig_w11(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    seen: List[Tuple[int, int]] = []
    for a, b in doc.text_units():
        for rx, suggest in _W11_CALQUES:
            for m in rx.finditer(doc.vis, a, b):
                s, e = m.start(), m.end()
                if MASK in doc.vis[s:e] or any(s < y and x < e for x, y in seen):
                    continue
                seen.append((s, e))
                out.append((s, e, "medium", f"直訳語・短縮漢語の候補（置き換え候補: {suggest}）"))
    return out


def sig_l01(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for a, b in doc.text_units():
        for m in _NO_CHAIN.finditer(doc.vis, a, b):
            if MASK not in m.group(0):
                out.append((m.start(), m.end(), "medium", "「の」が 3 回以上連続している"))
    return out


def sig_l02(doc: _Doc) -> List[Hit]:
    out: List[Hit] = []
    for a, b in doc.text_units():
        for m in _KANJI_RUN.finditer(doc.vis, a, b):
            if MASK not in m.group(0):
                out.append((m.start(), m.end(), "low", "漢字が 6 文字以上連続している（正式名称でなければほどく候補）"))
    return out


_SLIDE_LEAD_COMMA = re.compile(r"^(?:だから|そこで|結局|つまり|まずは|さらに|振り返れば|数字で言えば)、")
_SLIDE_TOPIC_COMMA = re.compile(r"(?:では|のは|とは|を)、")
_SLIDE_HEADING_TOPIC_COMMA = re.compile(r"(?:では|のは|とは|は|が|を|の)、")
_SLIDE_KEEP_COMMA = re.compile(r"(?:のに|ても|けれど|ながらも|なら|たら|ときは|場合は|ば|ので|ために|ためには)、")


def sig_m12_slides_comma(doc: _Doc) -> List[Hit]:
    """slides 専用: 見出し・短い 1 行箇条の、間を作るだけの読点を検出する。"""
    out: List[Hit] = []
    for r in doc.runs:
        if r["kind"] not in ("heading", "list"):
            continue
        for ln in r["lines"]:
            base = int(ln.get("content_start", ln["start"]))
            raw = doc.vis[base:ln["end"]]
            m_pre = re.match(r"^\s*#{1,6}\s+", raw) if r["kind"] == "heading" else None
            off = m_pre.end() if m_pre else 0
            body = raw[off:].strip()
            if not body or len(body) > 45 or "、" not in body or MASK in body:
                continue
            # カギ括弧内は対象外
            in_q = False
            quote_mask = [False] * len(raw)
            for idx, ch in enumerate(raw):
                if ch in "「『":
                    in_q = True
                quote_mask[idx] = in_q
                if ch in "」』":
                    in_q = False
            # 1) 文頭のつなぎ語直後の読点
            m_lead = _SLIDE_LEAD_COMMA.match(body)
            if m_lead:
                ci = off + m_lead.end() - 1
                if not quote_mask[ci]:
                    out.append((base + ci, base + ci + 1, "medium", "スライド見出し・1行箇条の文頭つなぎ語の読点"))
                continue
            # 2) 短い主題・目的語の直後の読点（逆接・条件・理由を除く）
            topic_rx = _SLIDE_HEADING_TOPIC_COMMA if r["kind"] == "heading" else _SLIDE_TOPIC_COMMA
            for m_tc in topic_rx.finditer(raw, off):
                ci = m_tc.end() - 1
                if quote_mask[ci] or ci - off > 18:
                    continue
                if _SLIDE_KEEP_COMMA.search(raw[max(off, ci - 6):ci + 1]):
                    continue
                out.append((base + ci, base + ci + 1, "medium", "スライド見出し・1行箇条の間を作るだけの読点"))
    return out


_DIALOGUE_QUOTE = re.compile(r"^\s*(?:[^\n「『：:]{1,12})?[「『](.+?)[」』]\s*$")
_DIALOGUE_COLON = re.compile(r"^\s*([^\n「『：:]{1,12})[：:]\s*(.+?)\s*$")


def sig_m13_dialogue_period(doc: _Doc) -> List[Hit]:
    """script 専用: 台詞の末尾に付いた「。」を検出する（台詞 6 件以上かつ末尾句点率 50% 以上のときのみ）。"""
    total = 0
    period_hits: List[Tuple[int, int]] = []
    for r in doc.runs:
        if r["kind"] not in ("paragraph", "list"):
            continue
        for ln in r["lines"]:
            base = int(ln.get("content_start", ln["start"]))
            raw = doc.vis[base:ln["end"]]
            if not raw.strip() or MASK in raw:
                continue
            mq = _DIALOGUE_QUOTE.match(raw)
            if mq:
                inner = mq.group(1)
                total += 1
                if inner.endswith("。"):
                    p = base + mq.end(1) - 1
                    period_hits.append((p, p + 1))
                continue
            mc = _DIALOGUE_COLON.match(raw)
            if mc:
                speaker = mc.group(1).strip()
                speech = mc.group(2)
                if speaker in ("日時", "場所", "場面", "シーン", "タイトル", "主題", "注", "備考"):
                    continue
                total += 1
                if speech.endswith("。"):
                    p = base + mc.end(2) - 1
                    period_hits.append((p, p + 1))
    if total < 6 or len(period_hits) * 2 < total:
        return []
    return [
        (s, e, "high", f"台詞末尾の句点（全 {total} 台詞中 {len(period_hits)} 件が「。」で終了）")
        for s, e in period_hits
    ]


SIGNALS: Dict[str, Callable[[_Doc], List[Hit]]] = {
    "P-01": sig_p01,
    "P-02": sig_p02,
    "P-03": sig_p03,
    "P-05": sig_p05,
    "P-06": sig_p06,
    "P-07": sig_p07,
    "P-08": sig_p08,
    "P-09": sig_p09,
    "S-01": sig_s01,
    "S-02": sig_s02,
    "S-04": sig_s04,
    "S-09": sig_s09,
    "D-02": sig_d02,
    "D-04": sig_d04,
    "C-03": sig_c03,
    "M-01": sig_m01,
    "M-02": sig_m02,
    "M-05": sig_m05,
    "M-06": sig_m06,
    "M-07": sig_m07,
    "M-08": sig_m08,
    "M-09": sig_m09,
    "M-10": sig_m10,
    "W-07": sig_w07,
    "W-08": sig_w08,
    "W-11": sig_w11,
    "L-01": sig_l01,
    "L-02": sig_l02,
}

OPT_IN_SIGNALS: Dict[str, Callable[[_Doc], List[Hit]]] = {
    "M-12": sig_m12_slides_comma,
    "M-13": sig_m13_dialogue_period,
}


# ------------------------------------------------------------------ W-01（辞書）と M-03（形態素）

_ALNUM = re.compile(r"^[A-Za-z0-9]+$")
_LEVELS = ("要修正", "要確認")
_LEMMA_CACHE: Dict[str, Optional[str]] = {}


def _occurrences(vis: str, term: str) -> List[Tuple[int, int]]:
    out = []
    pos = vis.find(term)
    while pos != -1:
        end = pos + len(term)
        ok = True
        if _ALNUM.match(term):
            ok = not (pos > 0 and vis[pos - 1].isascii() and vis[pos - 1].isalnum()) and not (
                end < len(vis) and vis[end].isascii() and vis[end].isalnum()
            )
        if ok:
            out.append((pos, end))
        pos = vis.find(term, pos + 1)
    return out


def _split_terms(value: str) -> List[str]:
    return [v.strip() for v in str(value).split("／") if v.strip()]


def _lemma_of(word: str) -> Optional[str]:
    if word not in _LEMMA_CACHE:
        _LEMMA_CACHE[word] = morph.single_lemma(word)
    return _LEMMA_CACHE[word]


def sig_m03_morph(doc: _Doc, toks: Sequence[Dict]) -> List[Hit]:
    out: List[Hit] = []
    for prev, t in zip(toks, toks[1:]):
        s, e = int(t["start"]), int(t["end"])
        if t["surface"] not in morph.FORMAL_NOUNS or t["pos"][0] != "名詞" or MASK in doc.vis[s:e]:
            continue
        if prev["pos"][0] in ("動詞", "助動詞") and str(prev["pos"][5]).startswith("連体形") and prev["end"] == s:
            kana = morph.FORMAL_NOUNS[str(t["surface"])]
            out.append(
                (
                    s,
                    e,
                    "medium",
                    f"「{t['surface']}」は「{kana}」に開く候補（前が動詞の連体形。形態素解析）。物や場所そのものを言うときは開かない",
                )
            )
    return out


def _w01_guidance(row: Dict[str, str], level: str, action: str) -> Tuple[str, str, str]:
    base = RULE_GUIDANCE[W01]
    val = str(row.get("value", ""))
    rep = str(row.get("replace", "")).strip()
    cond = str(row.get("condition", "")).strip()
    note = str(row.get("note", "")).strip()

    why = note if note else base["why"]
    if action == "flag":
        how = f"本文は変えず、「{rep}」とも書ける表記候補として確認事項へ回す。" if rep else "本文は変えず確認事項へ回す。"
        keep = "書き手が意図した表記・固有名・引用内はそのまま残す。"
    elif val == "normalized" and rep:
        how = f"「{rep}」へ直す。" + (f" {cond}" if cond else "")
        keep = base["keep"]
    else:
        how = cond if cond else base["how"]
        keep = base["keep"]
    return why, how, keep


def detect_w01(
    doc: _Doc,
    dict_rows: Sequence[Dict],
    toks: Optional[Sequence[Dict]] = None,
    disabled_dict_ids: Iterable[str] = (),
) -> List[Tuple[int, int, str, str, str, str, str, str, str]]:
    """辞書の NG 語の検出。戻り値は (start, end, level, action, conf, note, why, how, keep)。"""
    off_ids = set(disabled_dict_ids)
    by_lemma: Dict[str, List[Tuple[int, int]]] = {}
    for t in toks or []:
        if t["pos"][0] in ("動詞", "形容詞") and MASK not in doc.vis[t["start"]:t["end"]]:
            by_lemma.setdefault(str(t["lemma"]), []).append((int(t["start"]), int(t["end"])))

    active = [r for r in dict_rows if r.get("status", "active") == "active"]
    allowed_spans: List[Tuple[int, int, str]] = []
    for r in active:
        if r.get("value") == "allowed":
            for t in _split_terms(r.get("term", "")):
                allowed_spans.extend((s, e, t) for s, e in _occurrences(doc.vis, t))

    out: List[Tuple[int, int, str, str, str, str, str, str, str]] = []
    for r in active:
        if r.get("id", "") in off_ids:
            continue
        value = str(r.get("value", ""))
        if value == "allowed":
            continue
        unit = r.get("unit") or "body"
        taken: List[Tuple[int, int]] = []
        for t in sorted(_split_terms(r.get("term", "")), key=len, reverse=True):
            spots = _occurrences(doc.vis, t)
            lem = _lemma_of(t) if toks else None
            if lem:
                spots = spots + [se for se in by_lemma.get(lem, []) if se not in spots]
            for s, e in spots:
                if any(a <= s and e <= b and u != t for a, b, u in allowed_spans):
                    continue
                if any(s < y and x < e for x, y in taken):
                    continue
                # 「雛形です」「整形です」など漢字複合語の語末に対する「形です」「流れです」の誤検知を除外
                if t in ("形です", "流れです") and s > 0 and "\u4e00" <= doc.vis[s - 1] <= "\u9fff":
                    continue
                line = doc.line_at(s)
                heading = line is not None and line["kind"] == "heading"
                if (unit == "body" and heading) or (unit == "heading" and not heading):
                    continue
                taken.append((s, e))
                level = str(r.get("level")) if r.get("level") in _LEVELS else "要確認"
                action = "flag" if (value == "normalized" and level == "要確認") else "fix"
                conf = "high" if value in ("banned", "normalized") else "medium"
                note = f"{r.get('id', '')} {value}"
                if r.get("replace"):
                    note += f"｜置き換え: {r['replace']}"
                if r.get("condition"):
                    note += f"｜{r['condition']}"
                why, how, keep = _w01_guidance(r, level, action)
                out.append((s, e, level, action, conf, note, why, how, keep))
    return out


# ------------------------------------------------------------------ 公開 API

_STYLE_NAME = re.compile(r"^[a-z][a-z0-9-]{0,30}$")


def style_excludes(skill_dir: Path, name: str) -> List[str]:
    """スタイルプロファイル（フロントマター＋7軸トレイト）から停止すべき規則 ID 一覧を返す。"""
    import iibun_profile as prof
    resolved = prof.resolve_profile(Path(skill_dir), name)
    return list(resolved["detect_off"])


def detect(
    text: str,
    dict_rows: Optional[Sequence[Dict]] = None,
    disabled: Iterable[str] = (),
    fixed_phrases: Iterable[str] = (),
    use_morph: bool = True,
    style: Optional[str] = None,
    excluded: Optional[Dict[str, int]] = None,
    disabled_dict_ids: Iterable[str] = (),
    opt_in: Iterable[str] = (),
) -> List[Dict]:
    """機械検出（28 常駐 + 種別専用 opt_in）を実行し、self-contained な finding 一覧を返す。"""
    off = set(disabled)
    on_extra = set(opt_in)
    dict_off = set(disabled_dict_ids)
    if style in STYLE_DISABLED_DICT_IDS:
        dict_off.update(STYLE_DISABLED_DICT_IDS[style])

    doc = _Doc(text, fixed_phrases)
    toks = morph.tokens(doc.vis) if use_morph and morph.available() else []

    raw: List[Tuple[int, int, str, str, str, str, str, str, str, str]] = []
    for rule, fn in SIGNALS.items():
        hits = fn(doc)
        # mail スタイルでは W-07 のうち通常の返信・結び定型だけを外し、AI 指示の残りは残す（D61）
        if rule == "W-07" and style == "mail" and hits:
            kept_hits: List[Hit] = []
            dropped = 0
            for h in hits:
                seg = doc.vis[h[0]:h[1]]
                if _CHAT_PROMPT.search(seg):
                    kept_hits.append(h)
                else:
                    dropped += 1
            if excluded is not None and dropped:
                excluded["W-07"] = excluded.get("W-07", 0) + dropped
            hits = kept_hits
        if rule in off:
            if excluded is not None and hits:
                excluded[rule] = excluded.get(rule, 0) + len(hits)
            continue
        level, action = RULE_META[rule]
        g = RULE_GUIDANCE[rule]
        raw.extend(
            (s, e, rule, level, action, conf, note, g["why"], g["how"], g["keep"])
            for s, e, conf, note in hits
        )

    for rule in sorted(on_extra):
        fn = OPT_IN_SIGNALS.get(rule)
        if fn is None or rule in off:
            continue
        hits = fn(doc)
        level, action = RULE_META[rule]
        g = RULE_GUIDANCE[rule]
        raw.extend(
            (s, e, rule, level, action, conf, note, g["why"], g["how"], g["keep"])
            for s, e, conf, note in hits
        )

    if dict_rows and W01 not in off:
        for s, e, level, action, conf, note, why, how, keep in detect_w01(doc, dict_rows, toks, dict_off):
            raw.append((s, e, W01, level, action, conf, note, why, how, keep))

    if toks and M03 not in off:
        g = RULE_GUIDANCE[M03]
        for s, e, conf, note in sig_m03_morph(doc, toks):
            raw.append((s, e, M03, M03_LEVEL, "flag", conf, note, g["why"], g["how"], g["keep"]))

    # 重複を除き開始位置順へ整列
    dedup = sorted(set(raw), key=lambda x: (x[0], x[1], x[2], x[6]))
    findings: List[Dict] = []
    for n, (s, e, rule, level, action, conf, note, why, how, keep) in enumerate(dedup, start=1):
        if s >= e:
            continue
        findings.append({
            "id": f"f-{n:03d}",
            "rule": rule,
            "span": {"start": s, "end": e},
            "line": doc.line_number(s),
            "text": text[s:e],
            "action": action,
            "level": level,
            "confidence": conf,
            "detect": "machine",
            "note": note,
            "why": why,
            "how": how,
            "keep": keep,
        })
    return findings
