"""層 1 自動整合性テスト：
- 常時読込コンテキストが憲法上限（12,000字）以内であること
- 全17原則（judgment.md）の正規例がハードゲートに衝突しないこと
- 同梱辞書（ng.tsv）の全 normalized 行および代表 restricted 例がハードゲートに衝突しないこと
- 全26検出器に why/how/keep 1行ガイドが揃っていること
- 5コアスタイルと公開物サニタイズ（個人情報・内部パス混入なし）
"""
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent / "skills" / "iibun"
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import iibun_detect  # noqa: E402
import iibun_dict  # noqa: E402
import iibun_guard  # noqa: E402
import iibun_profile  # noqa: E402


def test_always_read_context_under_12000_chars():
    skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    keep_md = (SKILL_DIR / "rules" / "keep.md").read_text(encoding="utf-8")
    judgment_md = (SKILL_DIR / "rules" / "judgment.md").read_text(encoding="utf-8")
    for style in iibun_profile.ALL_STYLES:
        prof = iibun_profile.resolve_profile(SKILL_DIR, style)
        active_rules = iibun_profile.compile_active_rules(prof, keep_md, judgment_md)
        total = len(skill_md) + len(active_rules)
        assert total <= 12000, f"{style} の常時読込が上限超過: {total} > 12000"


def test_all_17_judgment_rules_present_and_collision_free():
    text = (SKILL_DIR / "rules" / "judgment.md").read_text(encoding="utf-8")
    ids = re.findall(r"^### (J-\d+)｜", text, re.M)
    assert ids == [f"J-{i:02d}" for i in range(1, 18)], f"J-01〜J-17 が揃っていません: {ids}"

    # 各ルールの `- 例: `A` → `B`` を抽出してハードゲート衝突ゼロを検証
    examples = re.findall(r"^- 例:\s*`([^`]+)`(?:（[^）]*）)?\s*→\s*`([^`]+)`", text, re.M)
    assert len(examples) >= 13, f"抽出された正規例が少なすぎます: {len(examples)}"
    for before, after in examples:
        res = iibun_guard.check_hard_gates(before, after)
        assert not res["hard_errors"], f"judgment.md 正規例がハードゲート衝突: {before!r} -> {after!r}: {res['hard_errors']}"


def test_bundled_dict_normalized_and_colliding_examples_pass_hard_gates():
    warns = []
    rows = iibun_dict.read_dict(SKILL_DIR / "dict" / "ng.tsv", warnings=warns)
    assert not warns, f"同梱 ng.tsv に不正行: {warns}"
    assert len(rows) >= 50

    for row in rows:
        if row["value"] == "normalized" and row["replace"]:
            terms = [t.strip() for t in row["term"].split("／") if t.strip()]
            reps = [r.strip() for r in row["replace"].split("／") if r.strip()]
            for i, term in enumerate(terms):
                rep = reps[i] if i < len(reps) else reps[0]
                before = f"この手順は{term}で確認します。"
                after = f"この手順は{rep}で確認します。"
                res = iibun_guard.check_hard_gates(before, after)
                assert not res["hard_errors"], f"{row['id']} ({term}->{rep}) がハードゲート衝突: {res['hard_errors']}"

    # v1 で衝突していた代表 restricted / normalized 例
    v1_collision_cases = [
        ("必ず必要です。", "必要です。"),                                      # ng-0062
        ("一番最初に確認します。", "最初に確認します。"),                         # ng-0059
        ("一般的に、手順は短いほうがよいです。", "手順は短いほうがよいです。"),     # ng-0077
        ("皆さまの一助になれば幸いです。", ""),                                 # ng-0013
        ("鍵は受付で返していただく形です。", "鍵は受付で返してください。"),         # ng-0006
        ("これは**「重要」**です。", "これは「**重要**」です。"),                 # M-08
        ("新しい版で回帰が出ました。", "新しいバージョンでリグレッションが出ました。"),  # W-11
        ("案内が少なければ、申し込みも少なくなります。", "案内が少ないと、申し込みも減ります。"),  # S-03
    ]
    for before, after in v1_collision_cases:
        res = iibun_guard.check_hard_gates(before, after)
        assert not res["hard_errors"], f"v1衝突ケースがハードゲートNG: {before!r} -> {after!r}: {res['hard_errors']}"


def test_all_32_machine_detectors_have_self_contained_guidance():
    expected_signals = {
        "P-01", "P-02", "P-03", "P-05", "P-06", "P-07", "P-08", "P-09",
        "S-01", "S-02", "S-04", "S-09", "D-02", "D-04", "C-03",
        "M-01", "M-02", "M-05", "M-06", "M-07", "M-08", "M-09", "M-10",
        "W-07", "W-08", "W-11", "L-01", "L-02",
    }
    expected_opt_in = {"M-12", "M-13"}
    assert set(iibun_detect.SIGNALS.keys()) == expected_signals
    assert set(iibun_detect.OPT_IN_SIGNALS.keys()) == expected_opt_in
    all_32 = expected_signals | expected_opt_in | {"W-01", "M-03"}
    for rule in all_32:
        g = iibun_detect.RULE_GUIDANCE.get(rule)
        assert g is not None, f"RULE_GUIDANCE に {rule} がありません"
        for k in ("why", "how", "keep"):
            assert g.get(k) and len(g[k].strip()) >= 5, f"{rule}.{k} が空または短すぎます"


def test_active_advise_under_3500_chars_for_all_24_styles():
    adv = (SKILL_DIR / "references" / "advise.md").read_text(encoding="utf-8")
    for style in iibun_profile.ALL_STYLES:
        prof = iibun_profile.resolve_profile(SKILL_DIR, style)
        compiled = iibun_profile.compile_active_advise(prof, adv)
        assert 1000 <= len(compiled) <= 3500, f"{style} の active_advise サイズが範囲外: {len(compiled)}"
        assert "エッジの保全" in compiled, f"{style} にエッジ保全レンズがありません"


def test_reading_load_detectors_l01_l02():
    hits = iibun_detect.detect("出荷状況の先の配送業者の確認を行い、短期作業者増員の影響を見ます。")
    assert any(f["rule"] == "L-01" for f in hits), f"L-01 が検出されません: {hits}"
    assert any(f["rule"] == "L-02" and "短期作業者増員" in f["text"] for f in hits), f"L-02 が検出されません: {hits}"


def test_all_24_styles_and_dict_tag_coverage_valid():
    expected = set(iibun_profile.ALL_STYLES)
    found = {p.stem for p in (SKILL_DIR / "rules" / "styles").glob("*.md")}
    assert found == expected, f"スタイルファイル不一致: diff={found ^ expected}"
    for s in expected:
        prof = iibun_profile.resolve_profile(SKILL_DIR, s)
        assert set(prof["attrs"].keys()) == set(iibun_profile.AXIS_VALUES.keys())
        # 安全核が絶対に抜かれていないこと
        assert not (set(prof["detect_off"]) & iibun_profile.CORE_PROTECTED_DETECT)
        assert not (set(prof["judgment_off"]) & iibun_profile.CORE_PROTECTED_JUDGMENT)
        ex = iibun_detect.style_excludes(SKILL_DIR, s)
        assert isinstance(ex, list)

    # 同梱 ng.tsv の全行が BUNDLED_DICT_TAGS に 1 件の漏れ・死んだ ID もなく分類されていること
    rows = iibun_dict.read_dict(SKILL_DIR / "dict" / "ng.tsv")
    ng_ids = {r["id"] for r in rows}
    tagged_ids = {i for ids in iibun_profile.BUNDLED_DICT_TAGS.values() for i in ids}
    assert ng_ids == tagged_ids, f"辞書タグ分類の過不足: missing={ng_ids - tagged_ids}, extra={tagged_ids - ng_ids}"


def test_no_private_leaks_in_public_skill_files():
    forbidden = ["/" + "Users/", "/" + "home/", "C:\\" + "Users\\"]
    for p in SKILL_DIR.parent.parent.rglob("*"):
        if not p.is_file() or p.suffix in (".pyc", ".svg", ".png") or any(x in p.parts for x in (".git", ".pytest_cache", "__pycache__")):
            continue
        if p.name == "test_rule_consistency.py":
            continue
        content = p.read_text(encoding="utf-8")
        for term in forbidden:
            assert term.lower() not in content.lower(), f"公開スキル内に禁止語 {term!r} が混入: {p}"


def test_false_positive_regressions():
    rows = iibun_dict.read_dict(SKILL_DIR / "dict" / "ng.tsv")

    # 1. 「雛形です」が ng-0006（形です）に誤ヒットせず、「返していただく形です」はヒットすること
    hits_ok = iibun_detect.detect("これは企画構成を考えるためのシート雛形です。", dict_rows=rows)
    assert not any(f["rule"] == "W-01" and "形です" in f["text"] for f in hits_ok)
    hits_ng = iibun_detect.detect("鍵は受付で返していただく形です。", dict_rows=rows)
    assert any(f["rule"] == "W-01" and "形です" in f["text"] for f in hits_ng)

    # 2. 宛名行（ご担当者さま 等）が M-05（句点欠落）に誤ヒットしないこと
    mail = "本文:\n経理・総務のご担当者さま\n\n新機能をご案内します。詳細は以下です。\n"
    hits_mail = iibun_detect.detect(mail, dict_rows=rows)
    assert not any(f["rule"] == "M-05" for f in hits_mail)
