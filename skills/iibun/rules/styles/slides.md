---
id: slides
label: スライド・発表資料
attrs:
  tone: neutral
  domain: business
  goal: decide
  format: slides
  audience: internal
  voice: institutional
  rigor: standard
detect_off: [P-01, P-02, P-07, M-05, L-02]
detect_on: [M-12]
dict_off_tags: []
judgment_off: [J-04, J-06, J-15]
judgment_focus: [J-01, J-07, J-17]
advise_lenses: [slide_density, weight_order]
---
## 直さない書き方
- 短い句や体言止めの見出し・箇条書き、ラベルと値の項目。
- 目次スライド、「ポイントは 3 つ」、まとめスライド。
- `---` のページ区切り、Marp 等のフロントマター、スピーカーノート。
- ページの数と順、ページ内の項目の順（説明文を勝手に足さない）。

## それでも直す・確かめること
- 長すぎる文の見出しを、そのページで扱う内容がわかる短い項目名へ整える（依頼で見出しの形を指定されたときは残す）。
- 見出しと 1 行箇条の、間を作るだけの不要な読点（`M-12` の指摘に従い、逆接・条件・理由・並列・カギ括弧内は残す）。
- 助詞が抜けて意味が 2 通りに取れる縮めすぎた標語見出し（1 通りに決まれば補い、決まらなければ確認事項へ）。

## 例
- 直さない: `## 導入効果：工数 30% 削減`
- 直す: `- 新しい手順では、承認の時間を短縮` → `- 新しい手順では承認の時間を短縮`
