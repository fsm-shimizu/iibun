"""iibun 段 1 の形態素解析（任意。SudachiPy があるときだけ使う）。

SPEC の D5・R11: スクリプトは標準ライブラリだけで動き、形態素解析は任意とする。SudachiPy と辞書
（sudachidict_core など）が入っていれば、辞書の語を辞書形どうしでも照合し、かなに開く名詞の候補を品詞で拾う。
入っていない環境、または環境変数 IIBUN_NO_MORPH=1 のときは available() が False を返し、
段 1 は文字列の簡易の照合（matching: simple）で動く。
"""
import os
from typing import Dict, List, Optional

_TOKENIZER = None
_MODE = None
_TRIED = False

# Sudachi が 1 回に解析できる量には上限がある（バイト数）。行の境で切って渡す
_CHUNK_BYTES = 30000

# 前が動詞・助動詞の連体形のときに、かなに開く候補にする名詞（M-03 の how の一覧のうち、1 字で漢字の語）
FORMAL_NOUNS = {"形": "かたち", "事": "こと", "時": "とき", "所": "ところ", "物": "もの", "為": "ため", "様": "よう"}


def _load() -> bool:
    global _TOKENIZER, _MODE, _TRIED
    if _TRIED:
        return _TOKENIZER is not None
    _TRIED = True
    if os.environ.get("IIBUN_NO_MORPH") == "1":
        return False
    try:
        from sudachipy import dictionary, tokenizer  # type: ignore
        _TOKENIZER = dictionary.Dictionary().create()
        _MODE = tokenizer.Tokenizer.SplitMode.C
    except Exception:  # SudachiPy か辞書が入っていない。簡易の照合で動く
        _TOKENIZER = None
    return _TOKENIZER is not None


def available() -> bool:
    """形態素解析を使えるか。"""
    return _load()


def _chunks(text: str) -> List[int]:
    """行の境で、上限に収まるように切る位置（各断片の始まり）。"""
    starts, pos, size = [0], 0, 0
    for line in text.splitlines(keepends=True):
        b = len(line.encode("utf-8"))
        if size and size + b > _CHUNK_BYTES:
            starts.append(pos)
            size = 0
        size += b
        pos += len(line)
    return starts


def tokens(text: str) -> List[Dict[str, object]]:
    """語の一覧。各語は start・end（text の中の位置）・surface・pos（品詞の 6 欄）・lemma（辞書形）・norm（正規化した表記）。"""
    if not _load():
        return []
    out: List[Dict[str, object]] = []
    starts = _chunks(text) + [len(text)]
    for a, b in zip(starts, starts[1:]):
        part = text[a:b]
        if not part.strip():
            continue
        for m in _TOKENIZER.tokenize(part, _MODE):
            out.append({"start": a + m.begin(), "end": a + m.end(), "surface": m.surface(),
                        "pos": tuple(m.part_of_speech()), "lemma": m.dictionary_form(), "norm": m.normalized_form(),
                        "reading": m.reading_form()})
    return out


def single_lemma(word: str) -> Optional[str]:
    """辞書の語が 1 語の動詞か形容詞なら、その辞書形を返す（活用形を辞書形どうしで照合する対象）。ほかは None。"""
    ts = tokens(word)
    if len(ts) != 1:
        return None
    t = ts[0]
    if t["pos"][0] in ("動詞", "形容詞") and t["surface"] == t["lemma"]:
        return str(t["lemma"])
    return None


def kana_matches_reading(text: str, start: int, end: int, kana: str) -> Optional[bool]:
    """text の start〜end の漢字を kana に開いた直しが、その語の読みに合うか。形態素解析が無ければ None。

    語を含む語（「分かる」の「分」なら「分かる」）の読みを平仮名にし、開いたかなで始まるかを見る。
    """
    if not _load():
        return None
    ts = [t for t in tokens(text) if t["start"] < end and start < t["end"]]
    if not ts:
        return None
    reading = "".join(str(t["reading"]) for t in ts)
    hira = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in reading)
    offset = start - int(ts[0]["start"])
    return hira.startswith(kana) if offset == 0 else kana in hira

