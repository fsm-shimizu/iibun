"""iibun_guard のハードゲート（H1〜H3）と Soft Warning（W_MEANING / W_NUM_FREQ / W_CONSISTENCY）検証。"""
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "skills" / "iibun" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import iibun_guard  # noqa: E402


def test_h1_protected_code_url_fixed():
    orig = "詳細は https://example.com/docs を参照し、`npm run build` を実行します。\n\n```python\nx = 1\n```\n"
    ok_edit = "詳細は https://example.com/docs を見て、`npm run build` を実行します。\n\n```python\nx = 1\n```\n"
    assert not iibun_guard.check_hard_gates(orig, ok_edit, fixed_phrases=["npm run build"])["hard_errors"]

    bad_url = orig.replace("https://example.com/docs", "https://example.org/docs")
    errs = iibun_guard.check_hard_gates(orig, bad_url)["hard_errors"]
    assert any(e["code"] == "H1_PROTECTED" for e in errs)

    bad_code = orig.replace("x = 1", "x = 2")
    errs = iibun_guard.check_hard_gates(orig, bad_code)["hard_errors"]
    assert any(e["code"] == "H1_PROTECTED" for e in errs)

    bad_fixed = orig.replace("詳細", "概要")
    errs = iibun_guard.check_hard_gates(orig, bad_fixed, fixed_phrases=["詳細"])["hard_errors"]
    assert any(e["code"] == "H1_PROTECTED" for e in errs)


def test_h2_numbers_hard_vs_soft_compression():
    orig = "誤出荷は37件（出荷41,200件の0.09%）でした。"
    dropped = "誤出荷は多数（出荷41,200件の0.09%）でした。"
    errs = iibun_guard.check_hard_gates(orig, dropped)["hard_errors"]
    assert any(e["code"] == "H2_NUMBERS" for e in errs)

    added = "誤出荷は37件（出荷41,200件の0.09%、前月比15%増）でした。"
    errs = iibun_guard.check_hard_gates(orig, added)["hard_errors"]
    assert any(e["code"] == "H2_NUMBERS" for e in errs)

    # 重複圧縮（29 と 18 が別箇所に残っている）→ ハードOK、W_NUM_FREQ の Soft Warning のみ
    orig2 = "後半に集中した29件のうち、短期作業者が担当した出荷は18件でした。18／29は約62％です。"
    compressed = "後半に集中した29件のうち、短期作業者が担当した出荷は18件（約62％）でした。"
    res = iibun_guard.check_hard_gates(orig2, compressed)
    assert not res["hard_errors"], f"重複圧縮がハードエラーになってはいけない: {res['hard_errors']}"
    assert any(w["code"] == "W_NUM_FREQ" for w in res["soft_warnings"])

    list_orig = "1. 手順Aを確認する。\n2. 手順Bを実行する。\n"
    list_edit = "- 手順Aを確認する。\n- 手順Bを実行する。\n"
    assert not iibun_guard.check_hard_gates(list_orig, list_edit)["hard_errors"]


def test_h3_markdown_structure():
    orig = "# 見出し1\n\n本文です。\n\n```bash\necho hi\n```\n"
    broken_fence = "# 見出し1\n\n本文です。\n\n```bash\necho hi\n"
    errs = iibun_guard.check_hard_gates(orig, broken_fence)["hard_errors"]
    assert any(e["code"] == "H3_MARKDOWN" for e in errs)


def test_w_meaning_and_sukunaku_narimasu_fix():
    # 「少なくなります」が否定語誤爆を起こさないこと
    orig = "案内が少ないと、申し込みも少なくなります。"
    edited = "案内が少ないと、申し込みも減ります。"
    changes = iibun_guard.compute_changes(orig, edited, [])["changes"]
    warns = iibun_guard.check_soft_warnings(orig, edited, changes, [], [], [])
    neg_warns = [w for w in warns if w["code"] == "W_MEANING" and "否定" in str(w.get("detail", ""))]
    assert not neg_warns, f"少なくなります で否定誤爆: {neg_warns}"

    # 本当に否定が変わったときは Soft Warning（説明有無フラグ付き）
    orig2 = "原因を断定できません。"
    edited2 = "原因を断定できます。"
    changes2 = iibun_guard.compute_changes(orig2, edited2, [])["changes"]
    warns2 = iibun_guard.check_soft_warnings(orig2, edited2, changes2, [], [], [])
    assert any(w["code"] == "W_MEANING" and not w["explained"] for w in warns2)

    changes3 = iibun_guard.compute_changes(
        orig2, edited2, [{"before": "断定できません", "after": "断定できます", "reason": "テスト理由"}]
    )["changes"]
    warns3 = iibun_guard.check_soft_warnings(orig2, edited2, changes3, [], [], [])
    assert any(w["code"] == "W_MEANING" and w["explained"] for w in warns3)


def test_compute_changes_and_notes_matching():
    orig = "原因を断定することはできません。また、手順を見直します。"
    edited = "原因を断定できません。手順を見直します。"
    notes = [
        {"before": "断定することはできません", "after": "断定できません", "reason": "回りくどい言い方を短くしました。"},
        {"before": "また、手順", "after": "手順", "reason": "飾りの接続語を外しました。"},
    ]
    res = iibun_guard.compute_changes(orig, edited, notes)
    changes = res["changes"]
    assert len(changes) == 2
    assert changes[0]["reason"] == "回りくどい言い方を短くしました。"
    assert changes[1]["reason"] == "飾りの接続語を外しました。"
    assert res["total_sentences"] == 2
    assert res["changed_sentences"] == 2


def test_table_diff_merging():
    orig = (
        "経緯は次のとおりです。\n\n"
        "　時期　　　事象\n"
        "　9月　　　21件\n"
        "　10月　　37件\n"
        "　11月　　未定\n"
    )
    edited = (
        "経緯は次のとおりです。\n\n"
        "| 時期 | 事象 |\n"
        "| --- | --- |\n"
        "| 9月 | 21件 |\n"
        "| 10月 | 37件 |\n"
        "| 11月 | 未定 |\n"
    )
    res = iibun_guard.compute_changes(
        orig,
        edited,
        [{"before": "時期　　　事象", "after": "| 時期 | 事象 |", "reason": "全角スペース表をMarkdown表にしました。"}],
    )
    assert len(res["changes"]) == 1, f"表変換が1ブロックにまとまっていません: {len(res['changes'])}"
    assert res["changes"][0]["reason"] == "全角スペース表をMarkdown表にしました。"
