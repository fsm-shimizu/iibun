---
id: minutes
label: 議事録・会議メモ
attrs:
  tone: neutral
  domain: business
  goal: record
  format: structured
  audience: internal
  voice: institutional
  rigor: standard
detect_off: [P-07, M-05]
detect_on: []
dict_off_tags: []
judgment_off: [J-01, J-04, J-15]
judgment_focus: [J-08, J-12]
advise_lenses: [fact_gap]
---
## 直さない書き方
- 「日時」「出席者」「議題」「決定事項」「ネクストアクション」などのラベルと値、体言止めの項目。
- 同じ文末の連続（「〜と共有した。〜と確認した。」）や伝聞の「〜とのこと」。
- 会議の進行順・議題の見出し構成。

## それでも直す・確かめること
- 発言者・作業した人・担当を引き受けた人の取り違えや主語抜け（本文から決まらなければ確認事項へ）。
- 原文にない決定事項・ToDo・「決定なし」・担当未定の勝手な追記は絶対にしない。
- 決定事項と単なる意見・検討案が混ざって読める箇所（確認事項へ）。

## 例
- 直さない: 「- **日時**: 2026年5月8日 14:00〜15:00 / - **決定**: 次回リリースを5月20日に設定」
- 確認事項へ: 「来週までに見積を作る。」→ 誰が担当するか原文に書かれていないため確認する。
