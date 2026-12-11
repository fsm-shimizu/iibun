---
id: script
label: 台詞・脚本・動画/音声台本・スピーチ
attrs:
  tone: casual
  domain: creative
  goal: express
  format: dialogue
  audience: public
  voice: character
  rigor: expressive
detect_off: [M-03, M-05, M-06, M-07, P-02, P-03, P-06, L-01, L-02]
detect_on: [M-13]
dict_off_tags: [ai_slop, colloquial_error, hedging, politeness_close]
judgment_off: [J-01, J-02, J-03, J-04, J-05, J-06, J-07, J-09, J-13, J-14, J-15, J-16, J-17]
judgment_focus: [J-08, J-10]
advise_lenses: [spoken_flow]
---
## 直さない書き方
- 台詞（`名前「…」`、`名前：…`、独立の `「…」`、ナレーション）の口調・方言・言いよどみ（……／――）・「！」「？」・短い文の重ね。
- ト書き（括弧内の動き、SE / BGM 指示、場面・コマ番号）の体言止めや箇条。
- 台詞の数と順序、話者名、シーン区切り（台詞を勝手に統合・分割しない）。

## それでも直す・確かめること
- **台詞末尾の「。」（`M-13`）**：台詞が 6 個以上で半分以上が「。」で終わっている場合、台詞末尾の「。」だけを外す（台詞内の文間の「。」とト書き・地の文の「。」は残す。音読教材など句点指定時は外さない）。
- 動画台本・スピーチ原稿で、耳で聞いたときに意味が取り違えやすい同音異義語や長すぎる 1 文（確認事項または自然な和語へ）。
- 台詞外の誤字脱字、ト書きで誰が何をするか読めない文、AI 指示の残り。

## 例
- 直さない: 「（SE：ドアが開く音）\n健太「え、もう帰るの？　早いって」」
- 直す（M-13）: 「健太「明日は早いんだ。」」→「健太「明日は早いんだ」」
