"""iibun_cli.py の統合テスト（prepare / finalize / dict / CRLF / 長文分割 / Sudachiなし）。"""
import json
import os
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent / "skills" / "iibun"
CLI = SKILL_DIR / "scripts" / "iibun_cli.py"


def run_cli(args, env=None):
    merged_env = dict(os.environ)
    merged_env.setdefault("IIBUN_PROFILE", "none")
    if env:
        for k, v in env.items():
            if v is None:
                merged_env.pop(k, None)
            else:
                merged_env[k] = v
    return subprocess.run(
        [sys.executable, str(CLI)] + args,
        capture_output=True,
        text=True,
        env=merged_env,
    )


def test_prepare_and_finalize_happy_path_and_crlf(tmp_path):
    doc = tmp_path / "draft.md"
    # Windows CRLF 改行で作成
    doc.write_bytes(
        "調査報告\r\n\r\n原因を断定することはできません。\r\n売上は100万円です。\r\n".encode("utf-8")
    )
    out_dir = tmp_path / "out"
    r1 = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_dir)])
    assert r1.returncode == 0, r1.stderr
    wp = json.loads(r1.stdout)
    assert wp["style"] == "report"
    assert wp["char_count"] > 0
    assert (out_dir / "_work" / "orig.md").exists()
    assert "\r" not in (out_dir / "_work" / "orig.md").read_text(encoding="utf-8")

    # 推敲結果とメモを書き出し
    (out_dir / "_work" / "edited.md").write_text(
        "調査報告\n\n原因を断定できません。\n売上は100万円です。\n", encoding="utf-8"
    )
    (out_dir / "_work" / "notes.json").write_text(
        json.dumps(
            {
                "policy": ["回りくどい言い方だけを短くします。"],
                "changes": [{"before": "断定することはできません", "after": "断定できません", "reason": "短くしました。"}],
                "kept": ["売上の数値は原文のまま残しました。"],
                "ask": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    r2 = run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_dir)])
    assert r2.returncode == 0, r2.stderr
    res = json.loads(r2.stdout)
    assert res["status"] == "ok"
    assert res["edit_count"] == 1

    # OUT 直下にはユーザー向け 3 ファイル + _work のみ
    top_names = sorted(p.name for p in out_dir.iterdir())
    assert top_names == ["_work", "final.md", "record.md", "report.html"]
    rec = (out_dir / "record.md").read_text(encoding="utf-8")
    assert "J-07" not in rec and "W-01" not in rec
    html_text = (out_dir / "report.html").read_text(encoding="utf-8")
    assert "断定" in html_text and "data:image/svg+xml" in html_text


def test_finalize_hard_gate_blocks_number_drop(tmp_path):
    doc = tmp_path / "draft.md"
    doc.write_text("合計は250件でした。\n", encoding="utf-8")
    out_dir = tmp_path / "out"
    assert run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_dir)]).returncode == 0
    (out_dir / "_work" / "edited.md").write_text("合計は多数でした。\n", encoding="utf-8")
    r2 = run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_dir)])
    assert r2.returncode == 2
    res = json.loads(r2.stdout)
    assert res["status"] == "hard_gate_failed"
    assert any(e["code"] == "H2_NUMBERS" for e in res["hard_errors"])
    assert not (out_dir / "final.md").exists()


def test_security_blocks_traversal_and_env(tmp_path):
    r_out = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", "/etc/passwd"])
    assert r_out.returncode == 3

    env_file = tmp_path / ".env"
    env_file.write_text("SECRET=123\n", encoding="utf-8")
    r_env = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(env_file)])
    assert r_env.returncode == 3


def test_proposal_suppresses_ng0009(tmp_path):
    doc = tmp_path / "prop.md"
    doc.write_text("本提案の費用および期間について承認をお願いします。\n", encoding="utf-8")
    out_dir = tmp_path / "out"
    r = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--style", "proposal", "--out", str(out_dir)])
    assert r.returncode == 0
    wp = json.loads(r.stdout)
    assert not any(f["text"] == "および" for f in wp["findings"])


def test_long_doc_split_and_auto_reassemble(tmp_path):
    para = "これは長文テスト用の段落です。意味を変えずに読みやすく整えるための文章を続けます。\n\n"
    text = "# 第1章\n\n" + (para * 55) + "# 第2章\n\n" + (para * 55)
    assert len(text) > 4000
    doc = tmp_path / "long.md"
    doc.write_text(text, encoding="utf-8")
    out_dir = tmp_path / "out"
    r1 = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_dir)])
    assert r1.returncode == 0
    wp = json.loads(r1.stdout)
    assert len(wp["sections"]) >= 2

    # 節ごとに編集ファイルを作成（ここでは無変更コピー）
    for sec in wp["sections"]:
        sec_path = Path(sec["file"])
        edited_path = Path(sec["edited_file"])
        edited_path.write_text(sec_path.read_text(encoding="utf-8"), encoding="utf-8")

    r2 = run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_dir)])
    assert r2.returncode == 0, r2.stderr
    assert (out_dir / "final.md").read_text(encoding="utf-8") == text


def test_dict_crud_and_no_morph_fallback(tmp_path):
    doc = tmp_path / "sample.md"
    doc.write_text("新機能を活用して業務を効率化します。\n", encoding="utf-8")

    # preview (dry-run)
    p = run_cli(
        ["dict", "preview", "--workdir", str(tmp_path), "--term", "活用", "--value", "restricted", "--doc", str(doc)],
        env={"IIBUN_NO_MORPH": "1"},
    )
    assert p.returncode == 0, p.stderr
    prev = json.loads(p.stdout)
    assert prev["hit_count"] == 1
    assert not (tmp_path / "iibun-local" / "dict" / "ng.tsv").exists()

    # add
    a = run_cli(
        [
            "dict", "add", "--workdir", str(tmp_path),
            "--term", "活用", "--value", "restricted",
            "--condition", "直す: 具体的な動作で言えるとき。", "--reason", "テスト登録",
        ],
        env={"IIBUN_NO_MORPH": "1"},
    )
    assert a.returncode == 0, a.stderr
    assert (tmp_path / "iibun-local" / "dict" / "ng.tsv").exists()
    assert (tmp_path / "iibun-local" / "dict" / "log.tsv").exists()

    # prepare picks up added term without Sudachi
    out_dir = tmp_path / "out1"
    r1 = run_cli(
        ["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_dir)],
        env={"IIBUN_NO_MORPH": "1"},
    )
    assert r1.returncode == 0
    wp = json.loads(r1.stdout)
    assert wp["matching"] == "simple"
    assert any(f["text"] == "活用" for f in wp["findings"])

    # retire stops matching
    ret = run_cli(["dict", "retire", "--workdir", str(tmp_path), "--term", "活用", "--reason", "不要"])
    assert ret.returncode == 0
    out_dir2 = tmp_path / "out2"
    r2 = run_cli(
        ["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_dir2)],
        env={"IIBUN_NO_MORPH": "1"},
    )
    wp2 = json.loads(r2.stdout)
    assert not any(f["text"] == "活用" for f in wp2["findings"])

    # list works
    lst = run_cli(["dict", "list", "--workdir", str(tmp_path)])
    assert lst.returncode == 0
    info = json.loads(lst.stdout)
    assert info["counts"]["bundled_active"] >= 50


def test_prepare_stdin_and_style_override(tmp_path):
    out_dir = tmp_path / "stdin_out"
    proc = subprocess.run(
        [sys.executable, str(CLI), "prepare", "--workdir", str(tmp_path), "--stdin", "--title", "直貼りテスト", "--out", str(out_dir)],
        input="記事を書くことができます。\n\n手順を紹介します。\n",
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    wp = json.loads(proc.stdout)
    assert wp["doc_name"] == "直貼りテスト"
    assert wp["char_count"] > 0

    (out_dir / "_work" / "edited.md").write_text("記事を書けます。\n\n手順を紹介します。\n", encoding="utf-8")
    (out_dir / "_work" / "notes.json").write_text(
        json.dumps(
            {
                "style": "blog",
                "policy": ["簡潔にします。"],
                "changes": [{"before": "書くことができます", "after": "書けます", "reason": "短くしました。"}],
                "kept": [],
                "ask": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    r2 = run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_dir)])
    assert r2.returncode == 0, r2.stderr
    rec = (out_dir / "record.md").read_text(encoding="utf-8")
    assert "スタイル: blog" in rec
    assert "直貼りテスト" in rec


def test_prepare_advise_macro_metrics_and_non_destructive_proposals(tmp_path):
    doc = tmp_path / "report.md"
    doc.write_text(
        "調査報告\n\n１．要点\n\n売上は100万円です。状況を確認します。\n\n２．詳細\n\n手順を見直します。結果を出します。\n",
        encoding="utf-8",
    )
    # 通常 prepare では macro_metrics が None（ゼロ負荷）
    out_norm = tmp_path / "out_norm"
    r0 = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_norm)])
    assert r0.returncode == 0
    wp0 = json.loads(r0.stdout)
    assert wp0["advise_enabled"] is False
    assert wp0["macro_metrics"] is None

    # --advise 付き prepare では全角数字見出し・文長統計・--intent を計測
    out_adv = tmp_path / "out_adv"
    r1 = run_cli([
        "prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_adv),
        "--advise", "--intent", "役員会での意思決定用",
    ])
    assert r1.returncode == 0, r1.stderr
    wp1 = json.loads(r1.stdout)
    assert wp1["advise_enabled"] is True
    assert wp1["intent"] == "役員会での意思決定用"
    mm = wp1["macro_metrics"]
    assert mm["intent"] == "役員会での意思決定用"
    assert mm["signals"]["heading_count"] == 2
    assert mm["signals"]["has_deadline"] is False
    assert mm["sentence_stats"]["count"] >= 4

    # finalize で edge と proposals（4件渡しても上限3件に丸められる）を非破壊で出力
    edited_text = doc.read_text(encoding="utf-8")
    (out_adv / "_work" / "edited.md").write_text(edited_text, encoding="utf-8")
    (out_adv / "_work" / "notes.json").write_text(
        json.dumps(
            {
                "policy": ["原文を維持します。"],
                "changes": [],
                "kept": [],
                "ask": [],
                "edge": ["数値が簡潔に示されている点"],
                "proposals": [
                    {"priority": "high", "target_section": "２．詳細", "premise": "意思決定を求める報告書なら", "topic": "判断依頼", "diagnosis": "推奨案がありません。", "proposal": "推奨案とデメリットを並べてください。", "expected_effect": "会議で決めやすくなります。"},
                    {"priority": "optional", "target_section": "本文全体", "premise": "前提2", "topic": "観点2", "diagnosis": "診断2", "proposal": "提案2", "expected_effect": "効果2"},
                    {"premise": "前提3", "topic": "観点3", "diagnosis": "診断3", "proposal": "提案3", "expected_effect": "効果3"},
                    {"premise": "前提4", "topic": "観点4", "diagnosis": "診断4", "proposal": "提案4", "expected_effect": "効果4"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    r2 = run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_adv)])
    assert r2.returncode == 0, r2.stderr
    res = json.loads(r2.stdout)
    assert res["proposal_count"] == 3
    assert (out_adv / "final.md").read_text(encoding="utf-8") == edited_text
    rec = (out_adv / "record.md").read_text(encoding="utf-8")
    assert "## 7. 追加の編集提案" in rec
    assert "［重要］" in rec and "［対象: ２．詳細］" in rec
    assert "意思決定を求める報告書なら" in rec
    html_text = (out_adv / "report.html").read_text(encoding="utf-8")
    assert "追加の編集提案" in html_text
    assert "追加の編集提案も反映して" in html_text
    assert "この文章の核（残すべき良さ）" in html_text
    assert "adv-high" in html_text and "adv-opt" in html_text and "２．詳細" in html_text
    assert "提案 3" in html_text and "提案 4" not in html_text


def test_advise_macro_h1_h2_even_spread_and_deadline_signal(tmp_path):
    # H1 タイトル＋均等な H2 が 4 節、過去日付のみ（期限なし）
    doc = tmp_path / "flat.md"
    doc.write_text(
        "# 調査報告\n\n10月14日から10月31日までの記録です。\n\n"
        "## 節1\n" + ("あ" * 120) + "。\n\n"
        "## 節2\n" + ("い" * 125) + "。\n\n"
        "## 節3\n" + ("う" * 118) + "。\n\n"
        "## 節4\n" + ("え" * 122) + "。\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_flat"
    r = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_dir), "--advise"])
    assert r.returncode == 0, r.stderr
    mm = json.loads(r.stdout)["macro_metrics"]
    assert mm["signals"]["has_deadline"] is False
    assert mm["signals"]["peer_section_count"] == 4
    assert any("文字数配分がほぼ均等" in h for h in mm["hints"]), mm["hints"]
    assert any("回答期限や見直し時点" in h for h in mm["hints"]), mm["hints"]

    # 期限語があれば has_deadline=True
    doc2 = tmp_path / "with_deadline.md"
    doc2.write_text("# 提案書\n\n11月10日までにご回答をお願いします。\n", encoding="utf-8")
    r2 = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc2), "--out", str(tmp_path / "out_dl"), "--advise"])
    assert r2.returncode == 0
    assert json.loads(r2.stdout)["macro_metrics"]["signals"]["has_deadline"] is True


def test_long_doc_advise_merges_section_proposals(tmp_path):
    """4,000字超の節分割ドキュメントで --advise の edge/proposals が finalize に正しく結合される。"""
    doc = tmp_path / "long_advise.md"
    body = "# 長文レポート\n\n" + "\n\n".join(
        f"## 節{i}\n" + ("テスト用の説明文です。" * 95) for i in range(1, 5)
    ) + "\n"
    doc.write_text(body, encoding="utf-8")
    out_dir = tmp_path / "out_long"
    r1 = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_dir), "--advise"])
    assert r1.returncode == 0, r1.stderr
    sections = json.loads(r1.stdout)["sections"]
    assert len(sections) >= 2
    for idx, sec in enumerate(sections, start=1):
        Path(sec["edited_file"]).write_text(Path(sec["file"]).read_text(encoding="utf-8"), encoding="utf-8")
        notes = {"policy": [], "changes": [], "kept": [], "ask": []}
        if idx == 1:
            notes["edge"] = ["事実の整理が丁寧です。"]
            notes["proposals"] = [{
                "priority": "high",
                "target_section": "節1",
                "premise": "意思決定を求める文書なら",
                "topic": "結論の先出し",
                "diagnosis": "結論が後半に置かれています。",
                "proposal": "冒頭に結論を1文置きます。",
                "expected_effect": "読み手が最初に判断軸をつかめます。",
            }]
        Path(sec["notes_file"]).write_text(json.dumps(notes, ensure_ascii=False), encoding="utf-8")
    r2 = run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_dir)])
    assert r2.returncode == 0, r2.stderr
    assert json.loads(r2.stdout)["proposal_count"] == 1
    assert "結論の先出し" in (out_dir / "report.html").read_text(encoding="utf-8")


def test_long_doc_refinalize_picks_up_updated_section_files(tmp_path):
    """再 finalize 時に sec*-edited.md / sec*-notes.json が更新されていれば古い結合結果を使わず再結合する。"""
    import time
    doc = tmp_path / "long_rerun.md"
    body = "# 長文再実行\n\n" + "\n\n".join(
        f"## 節{i}\n" + ("同じ説明文です。" * 150) for i in range(1, 5)
    ) + "\n"
    doc.write_text(body, encoding="utf-8")
    out_dir = tmp_path / "out_rerun"
    r1 = run_cli(["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_dir)])
    assert r1.returncode == 0, r1.stderr
    sections = json.loads(r1.stdout)["sections"]
    assert len(sections) >= 2
    for sec in sections:
        Path(sec["edited_file"]).write_text(Path(sec["file"]).read_text(encoding="utf-8"), encoding="utf-8")
        Path(sec["notes_file"]).write_text(
            json.dumps({"policy": ["初回方針です。"], "changes": [], "kept": [], "ask": []}, ensure_ascii=False),
            encoding="utf-8",
        )
    r_f1 = run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_dir)])
    assert r_f1.returncode == 0, r_f1.stderr

    # タイムスタンプ差を確保して sec1 のみ更新し、再 finalize
    time.sleep(0.02)
    s1 = Path(sections[0]["edited_file"])
    s1.write_text(s1.read_text(encoding="utf-8").replace("同じ説明文です。", "再修正後の説明文です。", 1), encoding="utf-8")
    n1 = Path(sections[0]["notes_file"])
    n1.write_text(
        json.dumps({
            "policy": ["2回目の方針です。"],
            "changes": [{"before": "同じ説明文です。", "after": "再修正後の説明文です。", "reason": "再修正しました。"}],
            "kept": [], "ask": [],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    r_f2 = run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_dir)])
    assert r_f2.returncode == 0, r_f2.stderr
    assert "再修正後の説明文です。" in (out_dir / "final.md").read_text(encoding="utf-8")
    assert "2回目の方針です。" in (out_dir / "record.md").read_text(encoding="utf-8")


def test_profile_two_tier_resolution_and_record_notice(tmp_path):
    """profile.md の 2 階層解決（workdir > user HOME > none）と record.md への明示を検証する。"""
    doc = tmp_path / "memo.md"
    doc.write_text("# 連絡\n\n明日の会議について共有します。\n", encoding="utf-8")
    fake_home = tmp_path / "fake_home"
    fake_home.mkdir()

    # 1. どちらも無いときは profile_source == "none"、record.md に未適用が明記される
    out_none = tmp_path / "out_none"
    r1 = run_cli(
        ["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_none)],
        env={"HOME": str(fake_home), "IIBUN_PROFILE": None},
    )
    assert r1.returncode == 0, r1.stderr
    wp1 = json.loads(r1.stdout)
    assert wp1["has_profile"] is False and wp1["profile_source"] == "none"
    (out_none / "_work" / "edited.md").write_text(doc.read_text(encoding="utf-8"), encoding="utf-8")
    (out_none / "_work" / "notes.json").write_text(json.dumps({"policy": [], "changes": [], "kept": [], "ask": []}), encoding="utf-8")
    assert run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_none)]).returncode == 0
    assert "利用者プロファイル: なし（共通ルールのみで推敲）" in (out_none / "record.md").read_text(encoding="utf-8")

    # 2. ~/.config/iibun/profile.md を置くと自動適用（profile_source == "user"）
    user_prof = fake_home / ".config" / "iibun" / "profile.md"
    user_prof.parent.mkdir(parents=True)
    user_prof.write_text("# 個人設定\n\n- 好みA\n", encoding="utf-8")
    out_user = tmp_path / "out_user"
    r2 = run_cli(
        ["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_user)],
        env={"HOME": str(fake_home), "IIBUN_PROFILE": None},
    )
    assert r2.returncode == 0, r2.stderr
    wp2 = json.loads(r2.stdout)
    assert wp2["has_profile"] is True and wp2["profile_source"] == "user"
    assert Path(wp2["profile_path"]).resolve() == user_prof.resolve()
    (out_user / "_work" / "edited.md").write_text(doc.read_text(encoding="utf-8"), encoding="utf-8")
    (out_user / "_work" / "notes.json").write_text(json.dumps({"policy": [], "changes": [], "kept": [], "ask": []}), encoding="utf-8")
    assert run_cli(["finalize", "--workdir", str(tmp_path), "--out", str(out_user)]).returncode == 0
    assert "利用者プロファイル: 適用済み（ユーザー設定）" in (out_user / "record.md").read_text(encoding="utf-8")

    # 3. WORK/iibun-local/profile.md があればユーザー設定より優先（profile_source == "workdir"）
    work_prof = tmp_path / "iibun-local" / "profile.md"
    work_prof.parent.mkdir(parents=True)
    work_prof.write_text("# 案件設定\n\n- 好みB\n", encoding="utf-8")
    out_work = tmp_path / "out_work"
    r3 = run_cli(
        ["prepare", "--workdir", str(tmp_path), "--doc", str(doc), "--out", str(out_work)],
        env={"HOME": str(fake_home), "IIBUN_PROFILE": None},
    )
    assert r3.returncode == 0, r3.stderr
    wp3 = json.loads(r3.stdout)
    assert wp3["has_profile"] is True and wp3["profile_source"] == "workdir"
    assert Path(wp3["profile_path"]).resolve() == work_prof.resolve()
