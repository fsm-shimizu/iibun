---
id: mail
label: メール・チャット連絡
attrs:
  tone: neutral
  domain: business
  goal: inform
  format: message
  audience: external
  voice: personal
  rigor: standard
detect_off: [M-06, P-03]
detect_on: []
dict_off_tags: [politeness_close]
judgment_off: [J-04]
judgment_focus: [J-02, J-08, J-10]
advise_lenses: [request_clarity]
---
## 直さない書き方
- 宛名（〇〇様、〇〇さん、各位）、冒頭の挨拶（お世話になっております、お疲れさまです）、結び（よろしくお願いいたします）、署名。
- クッション言葉（お手数ですが、恐れ入りますが）と原文の敬語の度合い（頼まれていないのに敬語を上げ下げしない）。
- チャット投稿での適度な絵文字や口語表現。

## それでも直す・確かめること
- 二重敬語（「ご覧になられる」等）や「ご〜する＋させていただく」の重なり（敬語の度合いは保って整える）。
- 何を依頼しているかが分からない文、主語と述語が噛み合わない文。
- 1 文に複数の依頼が混ざって返答しにくい文（1 通りに分けられれば分け、決まらなければ確認事項へ）。
- 本文に残った AI への指示（トーン指定など）。

## 例
- 直さない: 「お世話になっております。お手数ですが、添付をご確認いただけますでしょうか。」
- 直す: 「資料をご確認させていただきました。」→「資料を確認いたしました。」
