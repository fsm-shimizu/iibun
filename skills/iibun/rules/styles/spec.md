---
id: spec
label: 要件定義書・設計書・仕様書
attrs:
  tone: neutral
  domain: tech
  goal: instruct
  format: structured
  audience: internal
  voice: institutional
  rigor: strict
detect_off: [P-07, M-03, L-02]
detect_on: []
dict_off_tags: [kanji_open]
dict_off_ids: [ng-0008, ng-0009, ng-0070]
judgment_off: [J-04, J-07, J-15, J-16]
judgment_focus: [J-08, J-09, J-12, J-13]
advise_lenses: [ambiguity_gap, fact_gap, failure_verb]
---
## 直さない書き方
- 要件 ID（R1・FR-01 等）、`MUST` / `SHOULD` / `MAY`、エンドポイント・型名・スキーマ定義、識別子が主語の文。
- 仕様書の定型見出し（背景・目的・要件・非機能要件・エッジケース・未決事項）とラベル箇条書き・表。
- 条件を厳密に分ける長い条件文や「および」「〜することができる」などの厳密表現。

## それでも直す・確かめること
- 動作主体（クライアントかサーバーか、利用者かバッチか）が抜けた文は原文の語で補い、決まらなければ確認事項へ。
- 条件・例外・境界値（以上/超、以下/未満、タイムアウト時の挙動）が曖昧または章間で矛盾する箇所（確認事項へ）。
- 技術口語のぼかし（「API を叩く」「DB を触る」→「API を呼び出す」「DB を更新する」等、文脈に合う正確な動詞へ）。

## 例
- 直さない: 「R3: タイムアウト（30秒）超過時、クライアントは最大 3 回リトライするものとする。」
- 確認事項へ: 「100 件以上は分割する」「100 件を超えたらエラーとする」のように境界が食い違う箇所。
