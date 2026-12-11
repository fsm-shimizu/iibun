---
id: article
label: 技術記事・エンジニア向け解説
attrs:
  tone: neutral
  domain: tech
  goal: inform
  format: prose
  audience: public
  voice: institutional
  rigor: standard
detect_off: []
detect_on: []
dict_off_tags: []
judgment_off: [J-16]
judgment_focus: [J-03, J-12, J-13]
advise_lenses: [reusable_parts, kimi_rhythm, failure_verb, headline_fit]
---
## 直さない書き方
- 原文の常体（だ・である）か敬体（です・ます）。技術記事という理由だけで敬体にしない。
- コードブロック・コマンド・識別子（`retry_limit` が上限を決める等、識別子が主語の文を含む）。
- 対象読者・動作環境・前提バージョン・参照先を示す冒頭の一文。

## それでも直す・確かめること
- ぼやけた技術口語動詞や場所比喩（「触る」→「参照する」、「SQL を出す」→「発行する」、「明細の先の商品」→「明細に紐づく商品」）。
- 続く内容を予告するだけの導入（「本記事では〜を解説します」）や AI 指示の残り。
- ツールや設定だけで 100% 保証できない断定（「漏れを完全に防げます」等）。
- 初出で未定義の概念を後ろの節で説明する順読み負荷（確認事項へ）。

## 例
- 直さない: 「この記事は Python 3.11 以上を対象とします。`timeout` が 0 のときは無制限です。」
- 直す: 「シリアライザが明細の先の商品を触るたびに SQL を出します。」→「シリアライザが明細に紐づく商品を参照するたびに SQL を発行します。」
