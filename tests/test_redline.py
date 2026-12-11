"""iibun_redline の HTML 出力テスト（0件修正・要修正/要確認・Soft Warning 表示・内部ID除去）。"""
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "skills" / "iibun" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import iibun_redline  # noqa: E402


def test_redline_zero_edits_and_soft_warning():
    orig = "明日の会議は10時からです。"
    rec = (
        "## 1. 状態：完成\n- スタイル: general\n"
        "## 2. 編集方針\n- すでに明確なため原文を保ちます。\n"
        "## 3. 変えた所\n- なし\n"
        "## 4. 残した所\n- なし\n"
        "## 5. 書き手に確かめたい点\n- なし\n"
        "## 6. 実行した検査\n- 問題ありません。\n"
    )
    html_out = iibun_redline.build(
        orig=orig,
        final=orig,
        changes=[],
        record=rec,
        title="対象: sample.md",
        findings=[],
        soft_warnings=[{"code": "W_MEANING", "detail": "意味語の変化があります。", "explained": False}],
    )
    assert "修正箇所: <b>0</b>ヶ所" in html_out
    assert "自動検査の注意" in html_out
    assert "意味語の変化があります。" in html_out
    assert "（J-07）" not in html_out


def test_redline_strips_internal_rule_ids_in_reason():
    orig = "断定することはできません。"
    final = "断定できません。"
    changes = [
        {
            "id": "c-1",
            "orig": {"start": 0, "end": len(orig)},
            "new": {"start": 0, "end": len(final)},
            "before": orig,
            "after": final,
            "reason": "回りくどい言い方を短くしました（J-07）。",
        }
    ]
    rec = "## 1. 状態：完成\n## 2. 編集方針\n- 短くします。\n## 3. 変えた所\n- 短くしました。\n## 4. 残した所\n- なし\n## 5. 書き手に確かめたい点\n- なし\n## 6. 実行した検査\n- 完了。\n"
    html_out = iibun_redline.build(orig=orig, final=final, changes=changes, record=rec)
    assert "J-07" not in html_out
    assert "<del>" in html_out and "修正箇所: <b>1</b>ヶ所" in html_out
