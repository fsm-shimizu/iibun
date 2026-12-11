# 辞書管理ガイド（`iibun` 統合辞書サブフロー）

利用者の作業フォルダにある `WORK/iibun-local/dict/`（user 層）を管理する。同梱の辞書は書き換えず、user 層が上位として優先される（`user > domain > bundled`）。

## 1. 語の追加（軽量 2 ステップ：プレビュー → 確認後に追記）

1. **プレビュー（dry-run）**：まず何も書かずにヒット箇所と既存辞書との重なりを確認する。

```bash
python3 SKILL/scripts/iibun_cli.py dict preview \
  --workdir WORK \
  --term "<語（複数は／区切り）>" \
  --value <restricted|normalized|allowed> \
  [--replace "<置き換え先（normalized のとき）>"] \
  [--condition "<直す／直さない条件>"] \
  [--doc <確認用文書のパス>]
```

- 文脈で言い換え先が変わる語は `restricted` にし、`--replace` は指定しない。表記ゆれや誤記など置き換え先が 1 つに決まる語だけ `normalized` + `--replace` にする。誤検出を防ぎたい語は `allowed` にする。
- プレビュー結果（件数・ヒット文脈・既存行との重なり）を利用者に見せて確認を取る。

2. **追記（承認後）**：利用者の OK を得たら 1 コマンドで書き込む。

```bash
python3 SKILL/scripts/iibun_cli.py dict add \
  --workdir WORK \
  --term "<語>" \
  --value <restricted|normalized|allowed> \
  [--replace "<置き換え先>"] \
  [--condition "<条件>"] \
  [--level <要修正|要確認>] \
  [--reason "<登録の理由>"]
```

- `iibun-local/dict/ng.tsv`（または `allow.tsv`）へ安全に追記し、`iibun-local/dict/log.tsv` に履歴を 1 行残す。次回の推敲から自動で効く。

## 2. 語の廃止（同梱の語を止めることも可能）

```bash
python3 SKILL/scripts/iibun_cli.py dict retire \
  --workdir WORK \
  --term "<語>" \
  [--reason "<廃止の理由>"]
```

- user 層の行を `retired` にする。同梱辞書にしかない語を指定した場合は、user 層に `retired` の上書き行を追加して無効化する。

## 3. 辞書の一覧確認

```bash
python3 SKILL/scripts/iibun_cli.py dict list --workdir WORK
```

- 同梱・user 層の件数、user 層に登録された語、同梱行を上書きしている語を返す。
