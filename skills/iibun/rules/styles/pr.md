---
id: pr
label: PR 説明・リリースノート・変更報告
attrs:
  tone: neutral
  domain: tech
  goal: record
  format: structured
  audience: internal
  voice: institutional
  rigor: standard
detect_off: [P-07, M-05]
detect_on: []
dict_off_tags: []
judgment_off: [J-01, J-04, J-16]
judgment_focus: [J-08, J-12, J-13]
advise_lenses: [fact_gap]
---
## 直さない書き方
- 変更点と確認したことの箇条書き、チェックリスト（`- [x]`）、体言止めの項目（「期限切れキャッシュの削除処理を追加」）。
- テンプレートの見出し（概要・変更点・テスト・確認したこと）の数と順。
- 識別子が主語の文（`retry_limit` が上限を決める）や Issue / PR 番号参照。

## それでも直す・確かめること
- 「対応しました」「改善しました」のように変更内容の述語が抜けた文は、原文の語で何がどう変わったかまで書く。
- 実施済みと予定の取り違え、確認したことと確認していないことの混在（確認していない動作を確認済みと書かない）。
- 項目と値ではないのに `- **改善点**: 〜を改善しました` と二重書きになった太字ラベル箇条。

## 例
- 直さない: `- [x] pytest 26/26 PASS（Sudachi あり・なし双方）`
- 直す: 「キャッシュ周りを対応しました。」（原文に「TTL を 300 秒へ延長」とあるとき）→「キャッシュの TTL を 300 秒へ延長しました。」
