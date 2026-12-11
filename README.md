<p align="center">
  <img src="./docs/images/iibun-banner.svg" alt="iibun — AI-Slopな日本語を読みやすく整えるAgent Skill" width="840">
</p>

# iibun

AIに文章を書かせると、太字と箇条書きばかりで読みにくい文になりがちです。反対に「読みやすくして」と推敲を頼むと、契約書の定型文を勝手に削られたり、大事な数字や条件が変わっているのに気づけなかったりします。

`iibun` は、私たちが日々の提案書・報告書・技術記事・クライアント向け資料の作成で実際に使っている、日本語推敲の Agent Skill です。元のファイルは書き換えず、直した本文（`final.md`）、編集記録（`record.md`）、赤入れ HTML レポート（`report.html`）の 3 ファイルを出力します。

- 24文書タイプ×7軸の調整項目で、どんな文書にも対応
- Before/Afterがひと目で比較できるHTMLレポートを出力
- 3層構造のユーザー辞書を設定し、自分好みの編集を実現
- 執筆方針や文章構造に対しての編集提案付き
- 高速・軽量（Python 3.9+標準ライブラリのみで構成）

## 直すとこうなる

### 報告書：ねじれと表崩れを直し、矛盾は勝手に触らない

AI が書いた倉庫の誤出荷に関する調査報告書を、`iibun` に通したときの実際の変化です。

| 元の文 | 直した文 |
|---|---|
| そのうち24件は、同じ棚の列（C列）にある、箱の似た色違い・サイズ違いの商品でした。 | そのうち24件は同じ棚の列（C列）にある、箱の似た色違い・サイズ違いの商品の誤出荷でした。 |
| 現時点で原因や対応の効果を断定することはできません。 | 現時点で原因や対応の効果を断定できません。 |
| 追加時間とC列の誤出荷状況を示したうえで、継続可否を改めて判断する。 | 追加時間とC列での誤出荷の状況を示したうえで、継続するかどうかを改めて判断する。 |

全角スペースで並べていた経緯の行は、中身を 1 文字も変えずに Markdown の表へ整えました。一方で、本文の中に「10月14日〜24日」と「18日間」という日数の食い違いがあった箇所は、推測で書き換えずに「確認事項」として返しています。直せない矛盾は、そのまま書き手へ渡します。

### 文書タイプごとに「直すところ」と「守るところ」が変わる

単一の校正プロンプトは、契約書にも SNS にも同じ基準を当てて文章を壊します。`iibun` は 24 種類の文書タイプごとにルールを自動で差し替えます。

- 契約書・規程（`formal`）：`しなければならない`・`することができる`・`甲および乙` といった法的語尾や条文構造を守り、誇張表現や条番号の参照ミスだけを拾います。
- 発表スライド（`slides`）：体言止めや箇条書きの太字ラベルは残し、見出しの不要な読点や英語の直訳表現（`爆風半径`→`影響範囲`、`空回し`→`ドライラン`）だけを整えます。
- 動画・音声台本（`script`）：話し手の口調や感嘆符はそのまま残し、AI が台詞の末尾に付けがちな「。」だけを取り除きます。
- 技術記事（`article`）：コードブロックや専門用語、識別子を主語にした自然な技術表現を守り、「テーブルを触る」「SQLを出す」のようなぼやけた口語動詞だけを整理します。

### 赤入れ HTML レポートで、直した理由と確認事項がひと目で追える

推敲が終わると、ブラウザでそのまま開ける単一 HTML（`report.html`）が出力されます。「修正前後を比較 / 修正前 / 修正後」をタブで切り替えられ、赤（要修正）・黄（要確認）の色分けと番号ホバーで、どこをなぜ直したのかをひと目で追えます。

<p align="center">
  <img src="./docs/images/report-redline.png" alt="iibun 修正報告 HTML（修正前後の赤入れ比較）" width="840">
</p>

構成や説得力の助言も欲しいときだけ `--advise`（編集提案）を付けます。本文の構成は変えず、「この文章の残すべき良さ」と「優先度付きの編集提案（0〜3件）」を専用欄に出します。気に入った案があれば、後から「提案1を反映して」と伝えれば本文へ取り込めます。

<p align="center">
  <img src="./docs/images/report-advise.png" alt="iibun 修正報告 HTML（確認事項と追加の編集提案）" width="840">
</p>

## 導入と最初の 1 回

必要な環境は Python 3.9 以上のみです（標準ライブラリだけで動きます）。任意で `pip install sudachipy sudachidict_core` を入れると、活用形の辞書照合と形式名詞の品詞判定も有効になります。

### AI エージェント（CLI）で試す

Agent Skills の共通形式（`SKILL.md`）に準拠しています。Claude Code・Codex・Gemini CLI・Grok Build・Cursor などの対応ツールへ、次の 1 コマンドで入れられます。

```bash
npx skills add fsm-shimizu/iibun
```

入れたら、エージェントにこう話しかけるだけです。

```text
iibun で report.md を推敲してください。
```

元のファイルは書き換えず、`iibun-out/<日時>/` に `final.md`・`record.md`・`report.html` が出力されます。

<details>
<summary>ツール別の個別インストール・手動配置の手順を開く</summary>

#### Claude Code

```bash
git clone https://github.com/fsm-shimizu/iibun.git
mkdir -p .claude/skills
cp -R iibun/skills/iibun .claude/skills/
```

全プロジェクトで使う場合は `~/.claude/skills/` にコピーします。

#### Codex

```bash
git clone https://github.com/fsm-shimizu/iibun.git
mkdir -p .agents/skills
cp -R iibun/skills/iibun .agents/skills/
```

全プロジェクトで使う場合は `~/.agents/skills/` にコピーします。

#### Gemini CLI

```bash
gemini skills install https://github.com/fsm-shimizu/iibun
```

手動で置く場合は `.gemini/skills/iibun`（全プロジェクト共通は `~/.gemini/skills/iibun`）へコピーします。

#### Grok Build

```bash
npx skills add fsm-shimizu/iibun -g -a grok
```

手動で置く場合は `.grok/skills/iibun`（全プロジェクト共通は `~/.grok/skills/iibun`）へコピーします。

</details>

### Claude.ai / ChatGPT で試す

[Releases](https://github.com/fsm-shimizu/iibun/releases) から配布 ZIP（`iibun-v1.0.0-skill.zip`）をダウンロードします。

- Claude.ai：設定で「コードの実行とファイルの作成」をオンにし、ZIP を解凍せずそのままスキルとしてアップロードします。
- ChatGPT：チャットまたは Projects に ZIP を添付し、「ZIP を展開し、`SKILL.md` の手順に従って次の文章を推敲してください」と依頼します。Python 実行環境で動き、`report.html` をダウンロードできます。

## 場面別の使い方

| やりたいこと | 伝え方の例 |
|---|---|
| ファイルを推敲する | `iibun で report.md を推敲してください。` |
| チャット直貼り・直前の返答を直す | `iibun で次の文章を推敲してください。（本文を貼り付け）` または `iibun` だけ送信 |
| 構成や説得力の提案も受ける | `iibun で report.md を推敲しつつ、構成や説得力の編集提案も付けてください。` |
| 文書タイプや属性を指定する | `iibun で --style formal として契約書を推敲してください。` |
| 自分・チームの辞書に語を足す | `iibun の辞書に「活用」を追加してください（具体的な動詞で言えるときに直す）。` |

文書タイプは自動判定されますが、`--style report --attr goal=persuade,audience=external` のように 7 軸の属性を個別に上書きできます。

辞書へ語を追加するときは、既存の文書でどこに当たるかを事前確認（dry-run）してから、`iibun-local/dict/ng.tsv` と変更履歴 `log.tsv` に記録します。辞書は `user（個人） > domain（組織） > bundled（同梱）` の 3 層で適用されます。文体の好みは `iibun-local/profile.md`、独自の文書タイプは `iibun-local/styles/<名前>.md` で拡張できます。

### 毎回自動で効かせる

AI が書いた日本語ドキュメントをいつも `iibun` に通したいときは、プロジェクトの `CLAUDE.md` や `AGENTS.md`（全プロジェクト共通なら `~/.claude/CLAUDE.md` など）に次の 1 行を足します。

```text
記事・報告書・ドキュメント・PR説明文など、人に読ませる日本語の文章を書いたあとは、仕上げに iibun スキルで推敲してください。
```

## なぜこう設計したか

`iibun` は、長いプロンプトを 1 本渡して AI 任せに書き直させるやり方とは違う設計にしています。

### ルールを「足す」のではなく「抜く」

校正ルールをすべて AI に渡すと、読み込みが重くなるうえに、契約書から法的な定型表現を削るような過剰修正が起きます。`iibun` は実行時に 24 文書タイプ × 7 軸の属性（硬さ・領域・目的・形式・宛先・立ち位置・厳密性）を判定し、**その文書に関係のないルールを物理的に取り除いた専用ルールパック**を毎回自動で生成します。不要なルールを渡さないからこそ、ジャンルごとの保護が効き、読み込み量も 7,000〜10,500 字と軽く収まります。

### 検出と保護は Python、文脈の判断は AI

AI は自分の書き癖に気づきにくく、単純な文字置換だけでは文脈に合わない直し方をしてしまいます。そこで役割をはっきり分けています。

1. 前処理と機械検出（Python）：表記揺れ、AI 特有の言い回し、箇条書きの崩れなどを機械で洗い出します。
2. 文脈を踏まえた推敲（AI）：機械の指摘と専用ルールを見て、本当に読みやすくなる箇所だけを直します。
3. 保護チェック（Python ハードゲート）：コードブロック・URL・固定文言の破損や、数値の脱落・捏造を自動検査し、壊していれば出力を止めます。

### 直しすぎない（編集量ノルマなし）

すでに読みやすく書けている人間の文章まで無理に言い換えると、書き手の良さが消えます。`iibun` には「何件以上直す」というノルマがありません。十分に読みやすい文章であれば **0 件修正のまま終え**、書き手の語り口を残します。

<details>
<summary>対応する 24 文書タイプ × 7 軸の調整項目の一覧を見る</summary>

| 区分 | 種別 ID | 対象文書 |
|---|---|---|
| 発信・広報 | `blog` / `article` / `sns` / `mail-magazine` / `promo` / `press-release` / `interview` | ブログ・技術記事・SNS・メルマガ・宣伝文/LP・プレスリリース・インタビュー/導入事例 |
| 業務・連絡 | `proposal` / `report` / `incident` / `notice` / `minutes` / `mail` / `slides` | 企画書/稟議・報告書・障害報告・公式お知らせ/お詫び・議事録・メール/チャット・スライド |
| 実務・採用 | `manual` / `spec` / `pr` / `career` | 手順書/FAQ・要件定義/設計書（PRD/RFC/ADR）・PR 説明/変更ログ・求人票/職務経歴書 |
| 厳密・学術 | `formal` / `paper` | 公用文/規程/契約書/利用規約・論文/研究レポート |
| 表現・音声 | `essay` / `novel` / `script` | エッセイ/コラム・小説/創作・台詞/脚本/動画・スピーチ台本 |
| 汎用 | `general` | 上記にあてはまらない一般文書・短い連絡 |

- 7 軸の調整項目（`--attr key=value` で個別指定可）：`tone`（硬さ）・`domain`（領域）・`goal`（目的）・`format`（形式）・`audience`（宛先）・`voice`（立ち位置）・`rigor`（厳密性）
- 詳細は [`skills/iibun/references/styles.md`](./skills/iibun/references/styles.md) を参照してください。

</details>

## やらないこと・注意点

- 本文の構成を勝手に組み直すこと、論旨や事実の正誤判定、文章の点数付けは行いません。
- 外部資料と照合した事実確認や、資料からの新規作成は対象外です。先に下書きを書いてから `iibun` に通す使い方を前提にしています。
- 読み手との関係に応じた敬語の自動変換は行いません。
- 他の日本語校正スキルと同時に有効にしていると、指示が衝突して出力が安定しないことがあります。併用する場合は一方を無効にしてお試しください。

## テスト

24 文書タイプの自動抜き差し、ハードゲート、長文分割、辞書操作、`--advise`、Sudachi 有無の動作は標準テストスイートで検証できます。

```bash
python3 -m pytest tests -q
IIBUN_NO_MORPH=1 python3 -m pytest tests -q
```

## 制作・ライセンス

<p align="left">
  <a href="https://full-stack-marketing.com"><img src="./skills/iibun/assets/iibun-icon.svg" alt="iibun" width="42" align="left" hspace="12"></a>
  Built by <a href="https://full-stack-marketing.com">フルスタックマーケティング株式会社（Full Stack Marketing Inc.）</a><br>
  最新アップデート・制作の記録：<a href="https://x.com/fsm_shimizu">X（@fsm_shimizu）</a> ／ <a href="https://full-stack-marketing.com">コーポレートサイト</a>
</p>

<br clear="left">

[MIT License](./LICENSE)  
Copyright (c) 2026 Full Stack Marketing Inc.
