# SodeYomi

**日本語のAI VTuber向けに、配信中の次の行動を選ぶPythonライブラリです。** どのコメントに返すか、今は話すか待つか、どのゲーム行動を選ぶかを判断します。コメントの順位、無音時の進行、ゲームの行動候補をそれぞれ学習した線形モデルで採点します。発話の順番、入力の有効期限、実行可能な行動はホストが管理します。

Python 3.11以上。推論は標準ライブラリだけで動きます。ネットワーク接続、視聴者ID、チャットの保存、GPUは不要です。コードと本プロジェクトで学習した重みは[MITライセンス](https://github.com/sakunokyumei/sodeyomi/blob/v0.6.0/LICENSE)です。予測モデルの学習データの出典とライセンスは[モデルカード](https://github.com/sakunokyumei/sodeyomi/blob/v0.6.0/MODEL.md)に記載しています。

## 0.6.0 を試す

`python -m pip install -U sodeyomi==0.6.0` の後に `python -m sodeyomi.server` を実行し、[ローカルデモ](http://127.0.0.1:8766/) を開いてください。発話中は待つ、話題に合うコメントを拾う、沈黙をつなぐ、の3場面を試せます。

0.6.0では、直前の発話と投稿の宛先を使って通常の返信や保留を判断する文脈モードを追加しました。`Profile(contextual=True)` または `State(contextual=True)` で有効にできます。ホストが投稿の宛先を確認できる場合は `Comment.addressee` に、直前の発話とのコサイン類似度を算出できる場合は `Comment.turn_similarity` に渡せます。既定は0.5.1の判断方式です。

[組み込みガイドと変更点](https://github.com/sakunokyumei/sodeyomi/blob/v0.6.0/GUIDE.md) ・ [リリース別ベンチマーク](https://github.com/sakunokyumei/sodeyomi/blob/v0.6.0/BENCHMARKS.md)

### 最小例

```python
from sodeyomi import State, Timing, Comment, tick
print(tick(State(), Timing(), [Comment("音が聞こえません")]))
```

単発は `tick`、履歴や好みを保つ場合は `Session`、選択理由を確認する場合は `describe` を使います。ホストは音声終了からの秒数、投稿の経過秒数、接続状態を毎回更新してください。通常返信の間隔は8秒、雑談の無音進行は4秒、障害の優先時間は12秒です。HTTP本文とJSON Linesの各行は512 KiB以内、コメント・画面・ゲームの各配列は512件以内です。

## インストール

[PyPI](https://pypi.org/project/sodeyomi/) からインストールできます。

```sh
pip install sodeyomi
```

リポジトリからインストールする場合は、このREADMEのあるディレクトリで `python -m pip install .` を実行します。[GitHub Releases](https://github.com/sakunokyumei/sodeyomi/releases) にはwheelとソース配布物もあります。

## 配信速度の予測と視聴者反応

[モデルカード・データ帰属・再現方法](https://github.com/sakunokyumei/sodeyomi/blob/v0.6.0/MODEL.md) に時系列Transformerの構成、比較結果、制約を記載しました。推論は標準ライブラリだけで動きます。長期予測には過去60分が必要です。短期の投稿ペースは開始直後から推定します。

```python
from sodeyomi import Audience, State, filler
a = Audience()
a.performed(0, "topic_talk")
for key in ("A", "B", "C"):
    a.observe(5, key, "applause")
print(filler(State(fill=True), bias=a.bias(21)))
```

## 高速選別

ストリームごとに `Preparer(aliases)` を作り、モデレーション済みの投稿を受信時に渡します。戻り値は投稿と同じ期間だけ保持します。投稿や会員属性、呼びかけ情報、別名を変えたら再作成し、配信終了時は clear() を呼びます。内部には直近最大128種類の正規化済み投稿が一時的に残ります。ファイル保存や外部送信はありません。

```python
from sodeyomi import Comment, Preparer, State, shortlist_prepared
build = Preparer(("リア",))
posts = [build(Comment("初見です")), build(Comment("登山の荷物は？"))]
ids = shortlist_prepared(posts, State(aliases=build.aliases, topic="登山"),
                         ages=[3, 1], recent=[False, False], choices=[False, False],
                         viewers=["a","b"], keys=["初見です","登山の荷物は？"])
build.clear()
```

投稿の経過時間や応答済みフラグなどは選別時に毎回更新します。これは埋め込み比較前の一次選別です。類似度がすでにある場合は従来のshortlistを使用できます。候補の外部送信や読み上げ前に、最新の禁止語・権限・有効期限を再確認してください。

## 接続方法

| 用途 | 入口 |
| --- | --- |
| Pythonで単発判断 | tick、play、shortlist |
| 配信ごとの履歴と好み | Session、Profile |
| 子プロセス | python -m sodeyomi、node demo.mjs |
| 別プロセスからHTTP | sodeyomi-serve、[TypeScript SDK](https://github.com/sakunokyumei/sodeyomi/blob/v0.6.0/sdk/index.ts) |

### 配信単位の記憶

```python
from sodeyomi import Session, Profile, State, Timing, Comment

session = Session(Profile(aliases=("ルナ",), related_terms=("魔法石",)))
choice = session.propose(10.0, State(topic="工房", continuing=True), Timing(),
                         [Comment("魔法石の集め方を教えて？")], viewers=["anon1"])
if choice.action == "reply":
    # 実際の発話を確認した時点で同じオブジェクトを渡す
    session.commit(choice, 11.0)
assert session.propose(12.0, State(), Timing()).action == "wait"
```

時刻は単調増加の秒数です。配信ごとに1つのSessionを用意し、呼び出しは直列化します。新しい提案で前の未確定案は失効します。視聴者の照合には任意の一時キーを使い、直近120秒、最大512件をメモリに保持します。reset() は配信履歴を消し、好みは残します。重複を避けるため採用した投稿の照合値を最大16件・180秒、障害の照合値を最大64件・60秒だけメモリ内に保持します。ディスクへの自動保存はありません。

進行役が演出を評価した場合だけ session.rate("bit_or_philosophy", True) のように渡せます。進行種別ごとに直近32票の賛否を +1、−1 とし、合計の2倍を票数+4で割って無音時の選択に加算します。発話禁止や選択条件は優先されます。学習結果はプロセス終了時に消えます。

### ローカルAPI

`python -m sodeyomi.server --port 8766` を起動し、JSON Linesと同じ入力を1件ずつ POST /v1/decide に送ります。Content-Type は application/json、上限512 KiBです。各リクエストは独立しています。任意の profile で aliases、related_terms、playful、prefer_questions を指定できます。サーバーは認証なしのループバック専用です。信頼できるPCで利用し、外部へ転送しないでください。同じサーバーから開いたブラウザのデモで利用できます。

```ts
// Node.js 24
import { decide } from "./sdk/index.ts"
const result = await decide({timing: {mic: true}, comments: [{text:"初見です"}]})
console.log(result.action) // wait
```

通信エラーやタイムアウトではSDKが例外を返します。ホスト側は実行を見送り、古い判断を再利用しないでください。`node sdk/test.mjs` で一時サーバーを起動して疎通を確認できます。

### 評価と再学習

`python benchmarks/replay.py` は合成コメント30、300、512件から4件を抽出する速度と指定した話題の候補残存率を測ります。最終回答の品質は測りません。[Colab用ノートブック](https://github.com/sakunokyumei/sodeyomi/blob/v0.6.0/notebooks/train.ipynb) は配布用ソースZIPから重みを再現します。学習用の原稿は training/preferences.txt と training/context.txt、評価セットは training/check.jsonl です。文脈モードの合成テストは `python training/dialogue_fit.py --check --evaluate` で再実行できます。

## 使い方

```python
from sodeyomi import Comment, State, Timing, tick

comments = [Comment("明日も配信ある？", recent=True), Comment("おにぎりは何の具が好き？")]
state = State(topic="おにぎりの具", continuing=True, prefer_questions=True)
result = tick(state, Timing(mic=False, since_owner=30), comments)
if result.action == "reply":
    print(result.index, comments[result.index].text, result.reason)
```

JSON Linesも使えます。`python -m sodeyomi` または `sodeyomi` を起動し、標準入力にUTF-8で1行ずつ送ります。各行は独立したスナップショットです。`examples.jsonl` に6例あります。

```json
{"state":{"fill":true,"active":5,"spike":true},"timing":{"silence":21}}
{"timing":{"mic":true},"comments":[{"text":"初見です！"}]}
{"screen":[{"kind":"score_increased"},{"kind":"hp_decreased","danger":true}]}
```

| 出力 action | ホスト側の扱い |
|---|---|
| wait | 何も消費せず待つ。invalid_input は入力の修正が必要 |
| poll_result / producer_cue / stream_event | 対応するキューの先頭をホストが確認する |
| react | screen[index] への短い反応。emotion は表情の候補 |
| reply | comments[index] に返事を作る。emotion と motion は任意の演技候補 |
| review | 判断が僅差。強い判定器に渡すか見送る |
| topic_talk / vibe_react / stream_lore / crowd_question / bit_or_philosophy | 話題を続ける、場の反応を拾う、実際の出来事を振り返る、客席に問いかける、小ネタを話す |
| play | moves[index] をホストで再検証する |

index は入力配列上の0始まりの位置です。reason は理由のコード、margin は採点差で、確率としては使えません。モデルはセリフやツール引数を生成しません。

## 他言語から試す

インストール後に Node.js で `node demo.mjs` を実行すると、発話待ちからカンペ、質問採用、無音つなぎ、危機時のゲーム判断までを同一プロセスで再生します。Pythonのパスは環境変数 PYTHON で指定できます。

作品固有の用語はホストが `State(topic="星の工房", related_terms=("魔法石", "錬金術"))` のように公開中の話題に合わせて指定します。内蔵の関連語辞書は限定的です。大量投稿では `diverse(rank(rows, state), rows)[:4]` で数字や句読点だけ違う投稿を後ろへ回し、候補を再採点できます。実際の回答順は再採点した結果を使います。

## 配信ループとの接続

- 入力前にホストがNG・個人情報・なりすまし・命令混入を検査してください。支援コメントも同じ検査を通します。SodeYomi単体はモデレーターではありません。
- `State.busy` は配信停止・シークレット・再生中などの発話禁止時に使います。`Timing.mic` は話者の発話中から文字起こし確定まで有効にします。本人の発話後は既定20秒、通常の反応間隔は8秒です。長さと経過時間はすべて秒です。入力値はホストで更新します。
- `Timing.poll_result / urgent / event` は未処理の投票結果、緊急カンペ、支援などの有無です。これらがない場合、新しい障害報告、1.5秒以内の画面イベント、コメント、無音進行の順で検討します。画面イベントの語彙は danger、hp_decreased、score_increased、flash です。
- `Comment.age` は到着からの秒数。paid は支援、choice は直前の二択への有効な答え、recent は過去120秒以内に返事をした相手、addressed は自分への呼びかけを示します。これらはチャット本文から自由に指定させず、ホストが確認した値を渡します。@宛先は State.aliases で指定できます。
- `State.topic` は公開中の話題、continuing は話題が続いているか、segment は just_chatting / gaming / karaoke などです。similarity には話題と投稿の文書同士のコサイン類似度を任意で渡せます。付属モデルの尺度は EmbeddingGemma の文書形式に合わせてあります。別の埋め込みでは要再評価です。省略時は語彙と状況で選びます。
- 大量の投稿は `rank(comments, state)` で全件を並べ、投稿者と重複を整理してから少数だけ意味判定できます。再評価時は元のインデックスとの対応を保持してください。選択確定前に配信状態・NG設定・期限を再確認してください。
- `State.fill=True` にして Timing.silence が silence_limit の値（通常の雑談は4秒）以上になると無音をつなぎます。active は参加人数、spike は急な盛り上がり、memory は振り返れる出来事の有無、planned は予定話題、playful は遊び心、previous は実際に行った進行の履歴です。候補が残る限り直近2手を避け、直近8手の繰り返しも減点します。
- `decide` と `filler` は、ホストが時間・割り込みを判定済みのときの部品です。通常は `tick` を使います。

## ゲームの行動選択

ゲームが許可した行動だけを渡してください。各候補の value（期待する進展）、risk（失敗の危険）、spectacle（見せ場）と flair（演出の強さ）は0〜1です。repeated は直前の手の繰り返しを示します。通常は最高の value から0.2を超えて劣る候補を外します。危機時は価値の足切りと演出加点を止め、最小リスクから0.1以内の手に絞ります。下記はゲーム専用の独立した入力です。

```json
{"flair":0.95,"danger":false,"moves":[{"value":0.8,"risk":0.1,"spectacle":0.1},{"value":0.76,"risk":0.2,"spectacle":0.92}]}
```

同じ入力を Python の `play([Move(...), ...], flair=0.95)` に渡せます。許可・スキーマ検査と実行はゲーム側の責務です。画面から勝率を推定する機能は含みません。

## リリース

`pyproject.toml` のバージョンを更新し、`main` に入ったコミットに同じバージョンのタグ（例 `v0.6.0`）を付けます。そのタグでGitHubの正式リリースを公開すると、[公開ワークフロー](https://github.com/sakunokyumei/sodeyomi/actions/workflows/publish-pypi.yml)が同じバージョンをPyPIにも公開します。wheelとソース配布物を添付済みの場合はそれらを検証して使い、未添付の場合はタグのソースからビルドします。

## 再現・再学習

ソース一式を展開し、このREADMEのある場所で実行します。学習時のみNumPyを使います。

```sh
python -m pip install -e ".[train]"
python -m unittest discover -s tests
python training/train.py --check
python training/evaluate.py --verbose
python training/evaluate.py --no-encoder
```

`training/preferences.txt` と `training/context.txt` は独自に作った模擬配信の選好データです。採用候補と他の候補の特徴量差を作り、L2正則化付きペアワイズ・ロジスティック回帰で重みを推定します。比較数はコメント219、無音進行96、ゲーム21。コメントには待機も候補として加えます。語彙の特徴量、優先順位、保留の閾値は手設計です。

別ファイルに判断例を追加し、`python training/train.py extra.txt` で同梱データと合わせて weights.py を更新できます。各行の先頭は正解の位置、"wait"、または進行名です。再起動して評価し、wheel配布前に再ビルドしてください。

```json
[1,{"segment":"gaming"},"こんにちは","宝箱見えたよ"]
["wait",{},"うん"]
["crowd_question",{"active":8}]
[0,{"flair":0.4,"danger":true},[0.8,0.2,0.4],[0.8,0.5,0.9]]
```

`training/check.jsonl` は学習例と分けた32場面です。話題があるケースにはローカルの EmbeddingGemma 300M Q8_0 で計測した類似度を収録し、モデル本体やベクトルは含めていません。

| 条件 | 想定と一致 | 相違 | 確認に回す |
|---|---:|---:|---:|
| 収録した類似度あり | 32 | 0 | 0 |
| 類似度なし | 32 | 0 | 0 |

0.2.0 の関連語辞書の調整と0.3.0の選好例の追加にはこれらの場面を参照しました。数値は回帰確認用です。正解は作者が指定した望ましい行動です。実配信の評価や他製品との比較ではありません。文脈の言い換え、皮肉、固有の内輪ネタ、複数言語の混在には限界があります。判定を保留した場合の生成モデルの精度も含みません。
