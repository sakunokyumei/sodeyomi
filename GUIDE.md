# SodeYomi 0.5.1　配信への組み込み

## 最初に試す

`python -m sodeyomi.server` を実行し、[このPCのデモ](http://127.0.0.1:8766/) を開きます。模擬コメント・話題・コーナー・無音時間を編集できます。セリフ生成、音声、配信サービスへの接続は含みません。Python 3.11以上の標準ライブラリで判断します。

```python
from sodeyomi import Comment, State, Timing, Session, describe

s = State(topic="目玉焼き", continuing=True, fill=True, active=3)
rows = [Comment("次のゲームは？"), Comment("醤油派？")]
print(describe(s, Timing(playing=True), rows).preview)  # 1
print(describe(s, Timing(), rows).decision)            # reply
print(describe(s, Timing(silence=4, since_reply=4)).decision)  # crowd_question
```

## 変更点と入力の対応

### 発話のタイミング

1. `Timing.dead_air=None` は自動。通常の雑談は4秒、gaming は8秒、karaoke は10秒、asmr は14秒が基準です。盛り上がりやオチの直後は1秒短縮し、最低3秒です。以前の固定値は `Timing(dead_air=18)` で指定できます。
2. `reply_gap` は通常コメントと画面反応に適用します。無音進行は独立した `fill_gap` を下限とします。採用できるコメントが返信間隔を待っている場合は、無音進行で遮りません。
3. `pause` は auto、thought、joke、question、exhausted、awkward。直近の語尾や履歴による推定をホストが上書きできます。考え中は2秒延長します。
4. 再生中の `Direction.preview` で次の候補を確認できます。添字はその入力だけに有効です。実行時に期限や削除・禁止設定を確認し、選び直してください。
5. 到着から12秒以内の音声・画面障害報告は通常コメント、支援、画面反応より優先します。本人、共演者、再生・生成中、投票結果、緊急カンペ、配信イベントは優先されます。報告は事実確認のきっかけにとどめます。
6. 質問後は基準に1秒（盛況）、3秒（参加者2人以上または秒間0.1件以上）、5秒（静かな配信）を加えます。返事が来たら無音進行を待たずに通常の候補として扱います。
7. `generating` と `playing` は別々に指定します。無音は音声の再生終了から測ります。入力に渡すのは実時間で、生成や音声合成の所要時間は別です。

### 言語と文脈

8. 省略された質問は、話題の関連語や直前の名詞を手掛かりにします。
9. 「それ」「どっち」などの指示語を、話題継続中の質問に限り加点します。
10. 関連語辞書に加え、配信固有の語を `related_terms` で渡せます。
11. `utterances` に同じ話題の発話を古い順に渡します。通常は直近3件、careful は5件です。
12. `answered` の直近16件の質問と表記を正規化して照合します。Session は同一話題の直近180秒を使います。支援と二択は例外です。
13. `callbacks` は以前の話題を8件まで照合します。「前回」などの明示的な手掛かりも必要です。
14. 冗談・ツッコミ・皮肉の表記を特徴量とします。皮肉の意図は保証できません。
15. 宛先と `aliases`、ホスト確認済みの `addressed` を使い、視聴者同士の返信を除きます。
16. 話が5ターン以上続き盛り上がりが落ちたときは、話題を転換する質問への減点を緩めます。

### 演出と進行

17. `humor` は冗談や笑いの一致度です。
18. `clip` は切り抜き候補の目安です。笑い、反応の集中、画面イベントに基づく0〜1の値で、拡散確率ではありません。自動録画はしません。
19. `spike` や短期投稿量に応じ、短い返事や話題の継続を提案します。
20. `stance` は boke、tsukkomi、watch、listen、respond のいずれかです。
21. 釣りや連投予告の定型句を候補から外し、`excluded` に理由を返します。別途モデレーションが必要です。
22. `group` は一緒に返せる関連投稿を最大3件提案します。実行対象の主コメントは従来通り1件です。
23. 参加者3人以上で5秒以内に同系の笑い・拍手・相づちが3件以上あれば、最大12件を group にまとめて反応できます。投稿者の重複はホストで取り除いてください。
24. `topic_action=deepen` は盛り上がった話題の深掘りを促します。
25. `wrap` は長く続いた話の区切りです。
26. `recover` は気まずい間から次の話題への移行です。
27. `Profile(personality=...)` は balanced、gentle、comic、dry から選びます。
28. `expression / gaze / gesture` は表情・目線・動作の提案です。アバターに対応付けてください。
29. `length / energy` は返事の長さと勢いの目安です。
30. `partner` と `since_partner` で共演者のターンを守ります。交代の余白は `partner_gap`（既定1.2秒）です。

### 学習と評価

31. 日本語の模擬選好例を追加。コメント比較は163組から219組になりました。実在の配信者の選択は学習していません。
32. 利用権限のある選択ログを変換して模倣学習できます。手順は下記の通りです。
33. 採用候補と非採用候補、待機の特徴量差から順位付けを学習します。
34. `Session.observe` はメッセージ受信ごとに1回だけ呼びます。反応が確認された新しい進行を重視し、古い反応の影響を弱めます。
35. 配信者の明示的な好みを `rate` で登録し、`preferences()` と `load_preferences` でチャンネル別に引き継げます。自動保存はありません。
36. 60分未満の配信でも `Audience.pace(now)` が投稿量の目安を返します。
37. 直近5秒と30秒を集計します。1時間分が揃えば既存の長期予測も使います。
38. `confidence` は模擬検証セットでの返信の一致率を帯域別に平滑化した値です。検証3例未満や返信以外は None です。小標本の参考値です。
39. 模擬配信IDと明示された話題名の重複を検査して評価します。同じ語や質問形式は現れます。
40. 話題の根拠があり候補が拮抗した場合の保留を減らし、継続中で負の評価になった一般投稿は見送ります。
41. 秒単位の軽量な時系列推定は短期・中期・長期を6対3対1で合成し、最初の5秒は過大評価を抑えます。重みは手設計です。
42. `next_actions` は次の2段階の候補です。予約や自動実行はしません。

### 設定、確認、接続

43. `segment` に just_chatting、gaming、karaoke、asmr を指定します。歌唱中などは必ず playing または busy を立てます。
44. `quality` は fast（発話履歴の話題加点を省略。回答済みと過去話題は照合し、保留時は待機）、balanced、careful。詳細表示の候補上限は順に3、8、32件です。
45. `describe` は選択理由と `contributions` に特徴量ごとの加点・減点を返します。優先枠は点数より先に判定します。
46. `candidates` に元の添字、優先枠、点数、理由を返します。全候補が必要な場合は `rank` を使います。
47. `python -m sodeyomi.replay training/unseen.jsonl --trace` で各判断を再現します。
48. 同じ形式の実ログをローカルで評価できます。各行は独立した時点なので、経過秒と必要な履歴を含めます。
49. `connected=False` のときはチャット判断と無音進行を停止します。切断はホストが接続状態から指定します。
50. 日本語を中心に英語・韓国語・中国語・スペイン語の一部の挨拶、障害報告、関連語にも対応します。翻訳や一般的な多言語理解は含みません。
51. [Node.js](sdk/index.ts) の decide / describe、[Unity](sdk/SodeYomiClient.cs) のコルーチン、[Unreal Engine](sdk/SodeYomiClient.cpp) のHTTPコールバックを用意しました。ゲームエンジンの例は実機未検証です。実行前に添字の範囲と現在の発話可否を必ず確認してください。
52. デモ画面は同一オリジンから `POST /v1/describe` を呼び出します。`/v1/decide` は従来通りです。外部へのポート公開は想定しません。

## 時計と配信ログ

`Session.propose(now, state, timing, comments, explain=True)` で詳細を読み、実際に採用した場合だけ `session.commit(plan.decision, now)` を呼びます。再生終了時に `session.playback_ended(now, utterance)` を通知します。ホストは `Timing.silence` も更新してください。時刻は同じ単調増加の秒数です。新しい提案が出ると前の未確定案は無効です。

ログはUTF-8のJSON Linesです。stream は匿名の配信識別子、packet はAPI入力、expected は正解のコメント添字（0始まり）、待機なら null、進行なら行動名です。

```json
{"stream":"s1","packet":{"state":{"topic":"天文"},"comments":[{"text":"明日は？"},{"text":"天文台はどこ？"}]},"expected":1}
{"stream":"s2","packet":{"state":{"fill":true,"active":3},"timing":{"silence":4}},"expected":"crowd_question"}
```

```sh
python -m sodeyomi.replay /private/approved.jsonl
python training/slates.py --import-log /private/approved.jsonl --output /private/extra.txt --training-log /private/approved.jsonl --validation /private/validation.jsonl --test /private/test.jsonl
python training/train.py /private/extra.txt
python training/slates.py --training-log /private/approved.jsonl --validation /private/validation.jsonl --test /private/test.jsonl
```

変換対象は純粋なコメント選択と見送りです。返信を制約する時刻情報、画面イベント、支援、二択などを含む場面は変換から外します。変換ファイルには本文が含まれます。事前に匿名化し、公開用の作業ツリーから離して保管してください。最後の2コマンドはローカルの重みと一致率を更新します。データの利用権・再配布条件を確認し、個人用の更新を配布物に含めないでください。

## 0.5.1 の統合上の変更

- `Session` では未記名を `None` とし、数値0も有効な視聴者キーにします。通常投稿の優先枠・点数・経過秒まで同じなら、最近返信した時刻が古い人を先にします。支援の順序は維持します。
- `commit` 後は採用した投稿をホストのキューから外してください。補助的に本文の照合値と到着時刻（0.01秒単位）で同じ障害の再提示を抑えます。異なる投稿でも同時刻・同文なら区別できません。障害加点は12秒後から弱まり30秒でゼロです。ホスト確認済みの二択は35秒以内だけ有効です。
- 未接続中は `observe` を止めて `connected=False` で提案します。確定済みの票は保持し、進行中の反応窓と投稿量履歴は破棄します。再接続後は完全な60分が揃うまで短期推定だけを使います。反応の20秒は確定時からで、別行動の確定で中断します。終了数は `audience.completed`、中断数は `audience.interrupted` です。
- 話題名がある通常返信と進行を話題ターンに数えます。新たな観客反応は前回の反応確定から5秒を超えると再判定できます。直前の発話内容が不明なら `playback_ended(now)` を呼びます。直前の進行が問いかけのときは `Timing(pause="exhausted")` で通常待機を明示できます。
- 詳細には `band`、`samples`、`model_version` を追加しました。版はライブラリの版で、個別の再学習を識別しません。学習で重みが変わると校正表を無効化します。個人用の原ログを先に配信・話題単位で3分割し、上記の手順を使用してください。校正時は同じ学習ログを渡してください。Colabの出力は重みと校正表をまとめた ranker.zip です。
- `expected` は待機時に null、返信時に整数、その他は行動名です。期待値が review で実際も review なら一致、それ以外で実際が review なら保留です。配信のリプレイはゲーム入力を扱いません。
- JSON Linesで長すぎる行は読み飛ばし、次の行から再開します。HTTPは同時8接続までで混雑時は503です。ホストは最新の入力から再判断します。
- Unity例は配信ごとに `new SodeYomiClient.Channel()` を作り、`StartCoroutine(channel.Decide(json, count, stillAllowed, complete))` を呼びます。停止時は `channel.Cancel()`。Unreal例は `RequestSodeYomi(snapshot, current, count, stillAllowed, complete)`。current は要求世代とホストの生存を確認し、count は行動に対応する現在の配列長を返します。stillAllowed では既知の行動、元の投稿や手の同一性、発話可否、期限、権限を再検査してください。古い要求の通知は破棄します。これらのサンプルの呼び出し形式は旧版から変わりました。

## 文脈判断の試験導入（開発ブランチ）

配信セッションなら `Profile(contextual=True)`、スナップショット単位なら `State(contextual=True)` で有効にします。JSON Lines と HTTP では `profile.contextual` または `state.contextual` を `true` にします。既定値は `false` で、従来の呼び出しには0.5.1の判断を使います。`Decision`、`Direction`、`/v1/decide` と `/v1/describe` は既存の契約で受け取れます。

```python
from sodeyomi import Comment, Profile, Session, State, Timing

session = Session(Profile(contextual=True))
comments = [
    Comment("留め具はどこで買った？", addressee="other"),
    Comment("留め具を何で固定するの", addressee="self", turn_similarity=0.9),
]
plan = session.propose(
    10.0,
    State(topic="繕い物", continuing=True, utterances=("いま留め具を取り付けているよ。",)),
    Timing(), comments, viewers=(0, 1), explain=True,
)
```

1. `utterances` にはその話題で実際に再生済みの発話を古い順に渡します。`Session` の履歴を使う場合は、採用時に `commit`、音声終了時に `playback_ended` を呼びます。話題や発話を差し替えたら類似度も更新します。
2. `addressee` はホストが確認した宛先です。演者宛てが `self`、共演者・別の視聴者宛てが `other`、不明は省略または空文字です。通常投稿の `other` は候補外にします。新しい障害報告、支援、期限内の二択は既存の優先枠で扱います。`addressed` と `aliases` も引き続き使えます。
3. `similarity` には話題との類似度、`turn_similarity` には `utterances` の最後の発話とのコサイン類似度を −1〜1 で渡します。ホストの既存エンコーダーを使い、判断に必要な値だけ渡せます。発話が不明、話題が切り替わった、または同じエンコーダーで比較できないときは省略します。表現の尺度はエンコーダーによって変わるため、実環境で別途評価してください。
4. 権限・削除・期限・再生状態はホストの実行直前に再確認します。`review`・`wait`・`preview` は発話を予約しません。画面では危険指定のない `flash` を見送り、`danger`、`hp_decreased`、`score_increased` は既存の鮮度と順序を使います。観客への相づちは `Session` に `viewers` を渡すと、同系統の反応を確認できた異なる視聴者3人が条件です。HTTP と JSON Lines のスナップショットはホストで重複を取り除きます。
5. `contributions` に通常候補の文脈特徴と根拠不足による減点 `grounding` が出ます。`confidence` と `band` は `null`、`samples` は `0` です。候補が多い場合は `shortlist` に文脈を渡せます。`shortlist_prepared` は宛先を考慮する語彙ベースの一次選別なので、直前発話や埋め込みで救える候補を残すように件数を調整し、最後に `tick` または `Session.propose` を呼びます。宛先を更新した投稿は再準備します。

試験導入はチャンネル単位で切り替え、見逃し、誤割り込み、保留を確認できる場面から始められます。合成セットでの比較と再実行手順は、開発ベンチマークにあります。[ベンチマーク](BENCHMARKS.md)
