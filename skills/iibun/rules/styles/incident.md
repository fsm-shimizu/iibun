---
id: incident
label: 障害報告・インシデント報告
attrs:
  tone: neutral
  domain: tech
  goal: record
  format: structured
  audience: external
  voice: institutional
  rigor: standard
detect_off: [P-07, M-05]
detect_on: []
dict_off_ids: [ng-0001, ng-0002]
judgment_off: [J-01, J-04, J-16]
judgment_focus: [J-03, J-08, J-12]
advise_lenses: [fact_gap, decision_completeness]
---
## 直さない書き方
- 時刻と事象の箇条書きや表、体言止めの経過（「10:05 検知」「10:42 復旧」）。
- 「発生」「検知」「復旧」「影響範囲」「暫定対応」「恒久対応」などの報告語。
- 伝聞の「〜とのこと」、調査中の原因を「調査中」「特定できていません」と書く留保。

## それでも直す・確かめること
- 調査中の原因を断定へ変えない。伝聞や確度を変えない。
- 時刻の取り違え（見聞きした時刻と実際に障害が起きた時刻、時系列の逆転は確認事項へ）。
- 結びの大げさな精神論（「全社一丸となって」等）は内容を保ちつつ落ち着いた表現へ整える。
- 暫定対応と恒久対応、完了済みと実施予定の取り違え（確認事項へ）。

## 例
- 直さない: 「10:12 監視アラート検知 / 10:25 切り戻し開始 / 10:40 復旧確認」
- 確認事項へ: 「10:30 発生 → 10:20 復旧」のように時系列が逆転している箇所。
