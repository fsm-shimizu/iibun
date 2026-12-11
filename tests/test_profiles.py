"""24 文書種別 × 7 軸トレイト合成・4 層自動抜き差し・専用検出器（M-12 / M-13）・カスタム種別のテスト。"""
import json
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent / "skills" / "iibun"
SCRIPTS_DIR = SKILL_DIR / "scripts"
CLI = SKILL_DIR / "scripts" / "iibun_cli.py"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import iibun_detect  # noqa: E402
import iibun_profile  # noqa: E402


def run_cli(args):
    return subprocess.run(
        [sys.executable, str(CLI)] + args,
        capture_output=True,
        text=True,
    )


def test_formal_suppresses_legal_dict_and_removes_judgment_rules(tmp_path):
    doc = tmp_path / "contract.md"
    doc.write_text(
        "第1条 甲および乙は、事前の書面承諾を得た場合に限り再委託することができる。\n"
        "第2条 業務委託契約変更手続は、書面で出来るものとする。\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    r = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out), "--advise"])
    assert r.returncode == 0, r.stderr
    wp = json.loads(r.stdout)
    assert wp["style"] == "formal"
    # 法的硬語・漢字開き・L-02 が自動停止されていること
    hit_texts = {f["text"] for f in wp["findings"]}
    assert "および" not in hit_texts
    assert "することができる" not in hit_texts
    assert "出来る" not in hit_texts
    assert not any(f["rule"] == "L-02" for f in wp["findings"])

    # active_rules.md から J-07 / J-15 / J-16 が物理除去され、安全核 J-08/10/11/12 は残っていること
    ar = Path(wp["active_rules_path"]).read_text(encoding="utf-8")
    assert "### J-07｜" not in ar
    assert "### J-15｜" not in ar
    assert "### J-16｜" not in ar
    assert "### J-08｜" in ar and "### J-12｜" in ar
    # active_advise.md には ambiguity_gap が含まれ、kimi_rhythm は含まれないこと
    aa = Path(wp["active_advise_path"]).read_text(encoding="utf-8")
    assert "条件・例外・責任境界の曖昧さ" in aa
    assert "旗を立てる" not in aa


def test_slides_opt_in_m12_comma_and_suppresses_bullet_rules(tmp_path):
    doc = tmp_path / "deck.md"
    doc.write_text(
        "---\nmarp: true\n---\n\n"
        "# 新規導入では、工数を削減\n\n"
        "- だから、現場の承認が速い\n"
        "- 導入すれば、手戻りが減る\n"
        "- **効果**: 月 20 時間削減\n\n"
        "---\n\n"
        "# まとめ\n\n"
        "- 要件を、3 点に整理\n",
        encoding="utf-8",
    )
    out = tmp_path / "out_slides"
    r = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out)])
    assert r.returncode == 0, r.stderr
    wp = json.loads(r.stdout)
    assert wp["style"] == "slides"
    # P-07 / M-05 が抑制され、M-12 が不要読点だけ拾う（条件「導入すれば、」は残す）
    assert not any(f["rule"] in ("P-07", "M-05") for f in wp["findings"])
    m12 = [f for f in wp["findings"] if f["rule"] == "M-12"]
    assert len(m12) == 3, m12
    # 「導入すれば、」の行（行 8）は拾わないこと
    assert all(f["line"] != 8 for f in m12), m12

    # 他スタイル（report）では M-12 は発火しない
    hits_report = iibun_detect.detect(doc.read_text(encoding="utf-8"), style="report")
    assert not any(f["rule"] == "M-12" for f in hits_report)


def test_script_opt_in_m13_dialogue_period_and_hard_gate_pass(tmp_path):
    text = (
        "（SE：チャイム）\n"
        "健太「おはよう。もう来たんだ。」\n"
        "美咲「今日は早いんだよ。」\n"
        "健太「準備はできた。」\n"
        "美咲「まだ見れないんだ。」\n"
        "健太「急いで確認しよう。」\n"
        "美咲「分かった。」\n"
    )
    doc = tmp_path / "ep01.md"
    doc.write_text(text, encoding="utf-8")
    out = tmp_path / "out_script"
    r = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out)])
    assert r.returncode == 0, r.stderr
    wp = json.loads(r.stdout)
    assert wp["style"] == "script"
    # ら抜き言葉（見れない）は台詞保護のため抑制され、M-13 が台詞末尾の 6 件を検出
    assert not any(f["text"] == "見れない" for f in wp["findings"])
    m13 = [f for f in wp["findings"] if f["rule"] == "M-13"]
    assert len(m13) == 6, m13

    # 台詞末尾の「。」だけ外した本文（台詞内の「おはよう。」は維持）がハードゲートを通ること
    edited = text.replace("。」", "」")
    (out / "_work" / "edited.md").write_text(edited, encoding="utf-8")
    (out / "_work" / "notes.json").write_text(
        json.dumps({"policy": ["台詞末尾の句点だけを外しました。"], "changes": [], "kept": [], "ask": []}, ensure_ascii=False),
        encoding="utf-8",
    )
    r2 = run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out)])
    assert r2.returncode == 0, r2.stderr
    assert "おはよう。もう来たんだ」" in (out / "final.md").read_text(encoding="utf-8")

    # novel スタイルでは M-13 は発火しない
    hits_novel = iibun_detect.detect(text, style="novel")
    assert not any(f["rule"] == "M-13" for f in hits_novel)


def test_mail_w07_partial_exclusion_keeps_prompt_leak(tmp_path):
    doc = tmp_path / "reply.md"
    doc.write_text(
        "田中様\n\nお世話になっております。\n承知いたしました。明日までに送付いたします。\n"
        "カジュアルなトーンで書いてください。\nよろしくお願いいたします。\n",
        encoding="utf-8",
    )
    out = tmp_path / "out_mail"
    r = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out)])
    assert r.returncode == 0, r.stderr
    wp = json.loads(r.stdout)
    assert wp["style"] == "mail"
    w07 = [f for f in wp["findings"] if f["rule"] == "W-07"]
    # 「承知いたしました」は除外され、「カジュアルなトーンで」だけ残ること
    assert len(w07) == 1 and "カジュアルなトーンで" in w07[0]["text"], w07


def test_attr_override_and_custom_user_style(tmp_path):
    doc = tmp_path / "wp.md"
    doc.write_text("# 調査報告\n\n導入企業 50 社の結果をまとめました。\n", encoding="utf-8")
    out = tmp_path / "out_attr"
    r = run_cli([
        "prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out),
        "--style", "report", "--attr", "goal=persuade,audience=external", "--advise",
    ])
    assert r.returncode == 0, r.stderr
    wp = json.loads(r.stdout)
    assert wp["style"] == "report"
    assert wp["attr_overrides"] == {"goal": "persuade", "audience": "external"}
    assert "value_cta" in wp["profile_summary"]["advise_lenses"]
    aa = Path(wp["active_advise_path"]).read_text(encoding="utf-8")
    assert "価値訴求・反論先回り・CTA" in aa

    # 不正な --attr は終了コード 2
    r_bad = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--attr", "tone=invalid"])
    assert r_bad.returncode == 2

    # ユーザー独自スタイル iibun-local/styles/custom-note.md を差し込めること
    cdir = tmp_path / "iibun-local" / "styles"
    cdir.mkdir(parents=True, exist_ok=True)
    (cdir / "custom-note.md").write_text(
        "---\nid: custom-note\nlabel: 社内メモカスタム\nattrs:\n  tone: casual\n  rigor: expressive\n"
        "detect_off: [L-02]\njudgment_off: [J-06]\nadvise_lenses: [hook_clarity]\n---\n## 直さない書き方\n- 社内略語。\n",
        encoding="utf-8",
    )
    out_c = tmp_path / "out_custom"
    rc = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_c), "--style", "custom-note"])
    assert rc.returncode == 0, rc.stderr
    wpc = json.loads(rc.stdout)
    assert wpc["style"] == "custom-note"
    assert "L-02" in wpc["profile_summary"]["detect_off"]
    assert "### J-06｜" not in Path(wpc["active_rules_path"]).read_text(encoding="utf-8")


def test_detect_style_across_diverse_genres():
    cases = [
        ("press-release", "報道関係者各位\n株式会社テスト\n新サービス提供開始のお知らせ\n本件に関するお問い合わせ先"),
        ("incident", "障害報告\n10:00 発生\n10:05 検知\n10:30 復旧\n影響範囲と暫定対応"),
        ("minutes", "定例会議 議事録\n日時: 5/1\n出席者: A, B\n議題: 予算\n決定事項: 承認"),
        ("pr", "## 概要\n認証処理を修正\n## 変更点\n- トークン検証を追加\n## テスト\n- [x] pytest"),
        ("spec", "# 要件定義書\n機能要件と非機能要件を定義する。API 仕様は MUST で準拠。"),
        ("paper", "本研究では先行研究 [1] を踏まえ実験結果の有意差（p < 0.05）を示した。参考文献 [2]"),
        ("interview", "導入事例インタビュー\n── 導入前の課題を教えてください。\nQ. 効果はどうでしたか。A. 半減しました。"),
        ("notice", "重要なお知らせ\n日頃より当サービスをご利用いただき誠にありがとうございます。メンテナンス日時をお知らせします。"),
        ("career", "募集要項\n必須要件: 法人営業 3 年以上\n歓迎要件: SaaS 経験\n想定年収: 600〜800 万円"),
        ("sns", "AI推敲で一番効くのは直さない条件の明文化👇\n\nルールを足すほど壊れる #ライティング"),
        ("general", "明日の昼食は 12 時にしましょう。"),
    ]
    for expected, sample in cases:
        got, _ = iibun_profile.detect_style(sample)
        assert got == expected, f"期待 {expected} に対し {got}: {sample[:30]}"


def test_cwc_ported_s04_w11_ng8_and_dev_alias(tmp_path):
    doc = tmp_path / "tech.md"
    doc.write_text(
        "# 設計メモ\n\n"
        "これは単なる高速化ではなく、爆風半径を抑える改修です。\n"
        "妥当を確認したうえで、シームレスに移行することが重要です。\n",
        encoding="utf-8",
    )
    out = tmp_path / "out_dev"
    r = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out), "--style", "dev"])
    assert r.returncode == 0, r.stderr
    wp = json.loads(r.stdout)
    assert wp["style"] == "spec"
    rules = {f["rule"] for f in wp["findings"]}
    texts = {f["text"] for f in wp["findings"]}
    assert "S-04" in rules, wp["findings"]
    assert "W-11" in rules, wp["findings"]
    assert "爆風半径" in texts and "妥当を" in texts
    assert "シームレスに" in texts and "ことが重要です" in texts

    # essay / novel では S-04・W-11・ai_slop(+8行) が自動抑制されること
    out_es = tmp_path / "out_essay"
    r2 = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_es), "--style", "essay"])
    assert r2.returncode == 0
    wp2 = json.loads(r2.stdout)
    rules2 = {f["rule"] for f in wp2["findings"]}
    assert "S-04" not in rules2 and "W-11" not in rules2
    assert not any(f["text"] in ("シームレスに", "ことが重要です") for f in wp2["findings"])


def test_m12_heading_comma_and_m13_bullet_dialogue_and_singular_aliases(tmp_path):
    """M-12 見出し読点・M-13 箇条書き台詞・単数形エイリアス（slide/minute/slack/readme）を検証する。"""
    # 1. slides heading comma + singular alias 'slide'
    sl = tmp_path / "deck.md"
    sl.write_text(
        "---\nmarp: true\n---\n\n"
        "# デプロイの、影響範囲\n\n"
        "## 本日の、アジェンダ\n\n"
        "- もし障害が起きたら、直ちに切り戻す\n",
        encoding="utf-8",
    )
    r_sl = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(sl), "--out", str(tmp_path / "out_sl"), "--style", "slide"])
    assert r_sl.returncode == 0, r_sl.stderr
    wp_sl = json.loads(r_sl.stdout)
    assert wp_sl["style"] == "slides"
    m12_lines = {f["line"] for f in wp_sl["findings"] if f["rule"] == "M-12"}
    assert 5 in m12_lines and 7 in m12_lines, wp_sl["findings"]
    assert 9 not in m12_lines, "条件の読点は誤検知しないこと"

    # 2. script bullet dialogue M-13
    sc = tmp_path / "script_bullets.md"
    sc.write_text(
        "# 動画台本\n\n"
        "- 「こんにちは、今日は新機能を紹介します。」\n"
        "- 「まず手順から見ていきましょう。」\n"
        "- 「標準ライブラリだけで動きます。」\n"
        "- 「レポートがとても見やすいんです。」\n"
        "- 「ぜひ一度試してみてください。」\n"
        "- 「ご視聴ありがとうございました。」\n",
        encoding="utf-8",
    )
    r_sc = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(sc), "--out", str(tmp_path / "out_sc"), "--style", "script"])
    assert r_sc.returncode == 0, r_sc.stderr
    m13_hits = [f for f in json.loads(r_sc.stdout)["findings"] if f["rule"] == "M-13"]
    assert len(m13_hits) == 6, m13_hits

    # 3. Other singular/common aliases
    d = tmp_path / "short.md"
    d.write_text("# テスト\n\n確認します。\n", encoding="utf-8")
    for alias, want in [("minute", "minutes"), ("slack", "mail"), ("readme", "manual")]:
        r = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(d), "--out", str(tmp_path / f"out_{alias}"), "--style", alias])
        assert r.returncode == 0, r.stdout
        assert json.loads(r.stdout)["style"] == want


def test_wago_metaphor_dict_hits_proposal_and_suppressed_in_novel(tmp_path):
    """ng-0092〜ng-0097（和語丸め・比喩述語）が proposal で見出し含め検出され、novel で自動抑制される。"""
    doc = tmp_path / "prop.md"
    doc.write_text(
        "## 1｜比べに来る担当者\n\n"
        "使い方を調べて来る担当者へ、料金の比較で後押しします。\n"
        "毎月の報告が重くなり、稟議の材料を持ち帰れる 1 本の道を用意します。\n"
        "記事で答えを得る人のため、この優先の順で進めます。\n",
        encoding="utf-8",
    )
    r_prop = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(tmp_path / "out_prop"), "--style", "proposal"])
    assert r_prop.returncode == 0, r_prop.stderr
    texts = {f["text"] for f in json.loads(r_prop.stdout)["findings"]}
    for expected in ("比べに来る", "調べて来る", "後押し", "重くなり", "持ち帰れ", "道を用意", "答えを得る", "優先の順"):
        assert any(expected in t for t in texts), f"{expected!r} が未検出: {texts}"

    r_nov = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(tmp_path / "out_nov"), "--style", "novel"])
    assert r_nov.returncode == 0, r_nov.stderr
    nov_texts = {f["text"] for f in json.loads(r_nov.stdout)["findings"]}
    for suppressed in ("比べに来る", "後押し", "持ち帰れ", "重くなり", "答えを得る", "優先の順"):
        assert not any(suppressed in t for t in nov_texts), f"novel で {suppressed!r} が抑制されていない: {nov_texts}"
