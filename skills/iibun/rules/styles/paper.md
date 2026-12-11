---
id: paper
label: 論文・研究レポート・学術報告
attrs:
  tone: formal
  domain: academic
  goal: inform
  format: prose
  audience: public
  voice: institutional
  rigor: strict
detect_off: [S-09, M-03, L-02]
detect_on: []
dict_off_tags: [kanji_open, hedging, stiff_legal]
judgment_off: [J-07, J-15, J-16]
judgment_focus: [J-02, J-09, J-10, J-12]
advise_lenses: [ambiguity_gap, fact_gap]
---
## 直さない書き方
- 慎重な学術表現（と考えられる、示唆する、可能性がある、の範囲では、推測される）。断定へ強めない。
- 引用の表記（`[1]`, `(Smith et al., 2019)`）、数値、単位、有意水準（`p < 0.05`）、統計値、専門用語。
- 常体（だ・である調）と、条件を正確に限定する長文。

## それでも直す・確かめること
- 誤字脱字、主語と述語のねじれ、係り先が曖昧な文（係り先が 1 通りに決まるときだけ直す）。
- 「の」が 4 つ以上連続して読みにくい箇所（意味が 1 通りに決まるときだけ助詞・動詞でほどく）。
- 図表番号や本文中の数値・サンプルサイズ（`n`）の食い違い（確認事項へ）。

## 例
- 直さない: 「本実験の範囲では、提案手法が従来手法より有意に低い誤差を示したと考えられる（p < 0.01）。」
- 確認事項へ: 「本文では被験者 32 名とあるが、表 2 の合計が 30 名になっている点を確認してください。」
