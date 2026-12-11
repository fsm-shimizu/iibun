---
id: novel
label: 小説・物語・創作
attrs:
  tone: casual
  domain: creative
  goal: express
  format: prose
  audience: public
  voice: character
  rigor: expressive
detect_off: [M-03, M-05, M-06, M-07, P-02, P-03, P-06, P-09, L-01, L-02]
detect_on: []
dict_off_tags: [ai_slop, colloquial_error, hedging, politeness_close]
judgment_off: [J-01, J-02, J-03, J-04, J-05, J-06, J-07, J-09, J-13, J-14, J-15, J-16, J-17]
judgment_focus: [J-10]
advise_lenses: [cognitive_rhythm]
---
## 直さない書き方
- 会話文の口調・方言・ら抜き言葉・言いよどみ、短い文の連続、ダッシュ、三点リーダー。
- 読み取れる比喩、語り手の主観、あえて残した複数の解釈や余白。
- 地の文と会話文の文体の違い（敬語や常体をそろえない）。

## それでも直す・確かめること
- 明らかな誤字脱字、登場人物の名前や時系列の食い違い（確認事項へ）。
- 主語と述語が成り立たず文として壊れている箇所、動作と主語が釣り合わない破綻した比喩（分からなければ確認事項へ）。
- 本文に残った絵文字、チャット応答の名残、AI への指示。

## 例
- 直さない: 「『行ける？』『行けるって。……たぶん』彼女は笑わなかった。」
- 確認事項へ: 「第1章では『佐藤』、第3章では『斉藤』と表記が揺れている点を確認してください。」
