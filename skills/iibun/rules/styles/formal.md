---
id: formal
label: 公用文・規程・契約書・利用規約
attrs:
  tone: formal
  domain: business
  goal: record
  format: structured
  audience: external
  voice: institutional
  rigor: strict
detect_off: [M-03, L-02, P-07, M-07]
detect_on: []
dict_off_tags: [kanji_open, stiff_legal]
judgment_off: [J-01, J-04, J-07, J-15, J-16]
judgment_focus: [J-02, J-09, J-12]
advise_lenses: [ambiguity_gap]
---
## 直さない書き方
- 正式な漢語と定義された語（実施する、行う、届出、甲、乙、並びに、及び）。和語へ言い換えない。
- 法的な語尾：義務（しなければならない）、権限（することができる）、許可（してよい、差し支えない）、努力（努めるものとする）。
- 条文の形（第 1 条、項、号）、定義条項、ただし書き、厳密な長い条件文。

## それでも直す・確かめること
- 条件や例外がどの項・動作に掛かるか読み取りにくい文（掛かる先が 1 通りに決まるときだけ直し、決まらなければ確認事項へ）。
- 根拠のない誇張（飛躍的・画期的）や流行語、本文に残った AI 指示や絵文字。
- 条番号の飛び・参照条文の番号食い違い（確認事項へ）。

## 例
- 直さない: 「第3条 甲は、乙の事前の書面による承諾を得た場合に限り、本業務を第三者に再委託することができる。」
- 確認事項へ: 「第5条で『前条の定め』とあるが、内容が第3条を指しているように見える点を確認してください。」
