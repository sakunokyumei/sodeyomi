# SodeYomi 0.5.1 — model card

## Audience forecast (unchanged since 0.4.1)

Training source: [TwitchChat](https://osf.io/39ev7/) by Charles Ringer, Mihalis A. Nicolaou and James Alfred Walker (2020), [paper](https://doi.org/10.1609/aiide.v16i1.7439). The original project and the [pinned Hugging Face distribution](https://huggingface.co/datasets/Michielo/twitchchat/tree/078d1738a6a67b2ae9136b5635d7bc3b14e31721) identify the dataset as [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

SodeYomi aggregates timestamps into minute counts, groups splits by streamer ID, and fits new parameters. Training uses timestamps and streamer IDs for this purpose. It does not use message bodies or viewer IDs. The repository and release files do not bundle the dataset.

SodeYomi's code and its newly trained parameters in `sodeyomi/_forecast.py` are available under the [MIT License](LICENSE). The upstream dataset remains under its own terms. Keep this attribution when redistributing the parameters. No endorsement by the dataset authors is implied.

## Reproduction

Use Python 3.12 and install pip extras `.[forecast]`. Run `python training/download.py PATH_TO_FOLDER` in an environment with HTTPS access. Use a dedicated empty data folder outside the source tree. The downloader checks all three pinned shard digests. Run `python training/forecast.py PATH_TO_FOLDER`. The reference run used PyTorch 2.16.0 CPU and seed 477. Floating-point differences across runtimes are expected.

## Method and results

Use the previous 60 complete minutes to predict the next minute's log(1+messages). A one-head Transformer uses 12 five-minute patches, learned positions, width 12, a residual connection and a 16-unit feed-forward layer. The last token attends to the full hour. This is a traffic model. It has no text or audio inputs. Linear rankers still handle language features, game choices and show pacing.

| Split | Streamers | Documents | Source events | Windows |
|---|---:|---:|---:|---:|
| Train |427|1143|11828205|195760|
| Validation |70|191|1787547|34603|
| Test |53|107|539349|15667|

SHA-256 of streamer ID modulo 10 assigns 0–7 to train, 8 to validation and 9 to test. Windows overlap within a document. The incomplete last minute is excluded. Eight epochs, checkpoint selected by validation error. Test mean absolute error in log1p units, lower is better.

| Method | MAE |
|---|---:|
| Previous minute |0.467609|
| Last five minutes, log mean |0.445614|
| Last hour, log mean |0.480490|
| EWMA on log counts (validation-selected coefficient 0.4) |0.421641|
| Transformer |0.406772|

Run `python benchmarks/forecast_eval.py PATH_TO_FOLDER` for the additional EWMA comparison and standard-library inference parity check.

Offline windows drawn from long Twitch streams may not represent Japanese VTubers or cold starts. An absence of messages cannot distinguish silence from a disconnected feed. No claim about entertainment, revenue or retention follows from these errors.

## Online feedback

One Audience per stream. Call bias(now) periodically with seconds; record each eligible chat via observe(now, ephemeral_key, reaction). Mark a delivered filler via performed(now, kind). Cancel on interruption. Over 20 seconds only the first recognized reaction per viewer counts, at most 128 viewers and at least three. Heart, applause and laughter score +1 and confusion scores −1. These are noisy proxies. The most recent 24 qualified windows per action contribute a bounded, shrunk bias. No automatic update to global weights, no text retention. Use filler(state, bias=audience.bias(now)). Hard constraints still apply. There is no attribution guarantee when multiple events overlap.

## Short-term feedback and ranking in 0.5.0

Qualified windows use a decay factor of 0.92 per earlier window, with four neutral pseudo-votes. The hand-set pace estimator blends counts from 5 seconds, 30 seconds and the long forecast when available. Without that forecast the 30-second estimate supplies its share. A host connection flag distinguishes dropout from an idle audience.

The chat ranker uses 219 pairwise comparisons from original synthetic preferences. No human streamer choices, viewer identities or streams were collected for this update. Training uses NumPy, inference uses the standard library. The timing rules, multilingual expressions, performance direction, humor and clip scores are heuristics. They do not measure viewer retention.

A separate synthetic validation file contains 30 snapshots. For each reply score band with at least three observations, confidence is (agreements + 1) / (replies + 2). It is unavailable outside supported bands. The small sample and different band sizes can yield non-monotonic estimates. Validation yielded 24 replies across three supported bands. On 27 additional synthetic snapshots from five disjoint simulated stream IDs and 15 explicit topic names absent from training and validation, 26 choices agreed, one was deferred, and none disagreed. The Brier score of 0.01121 covers only 22 replies. No estimates for wait or review were included. Three other snapshots with seen topics are regression fixtures, including a zoo example used to improve the vocabulary. These tests use authored examples, not independent audience evidence.

Reproduce with `python training/train.py --check`, `python training/slates.py --check` and `python -m sodeyomi.replay training/unseen.jsonl`. Personal training should use a fresh disjoint validation set. See GUIDE.md for input fields, limitations and privacy.

## 0.5.1 runtime notes

The shipped coefficients are unchanged. A transport interruption clears the traffic history and cancels the active feedback window. The technical-report bonus fades linearly between 12 and 30 seconds. Reply metadata reports band and validation sample count alongside the package version. Medium, strong and priority bands have 12, 7 and 5 examples respectively. These small synthetic samples do not establish reliability on live streams. Personal training invalidates the calibration table when coefficients change. The forecast trainer verifies shard digests and split counts before fitting.

## Opt-in dialogue policy (development branch)

`State(contextual=True)` or `Profile(contextual=True)` enables an ordinary-reply ranker that uses the legacy utility and cues from the current topic, latest spoken turn, Japanese question forms, rhetorical forms and backchannels. An authorized host can supply the addressee and a cosine against the latest turn. The runtime keeps the inputs within the snapshot and returns weighted contributions through `describe`. The host's turn constraints and the priority tiers for technical reports, support and choices run before ordinary selection.

The 108 snapshots in `training/dialogue` are original synthetic scenes with frozen labels. Streams, exact normalized topic names and source scripts do not cross splits. One author wrote the scenes and assigned the semantic cosine fixtures. The legacy 219 comparison pairs supply the fixed baseline utility. The new fit uses 40 pairs from 25 discretionary training snapshots, including the utility-zero wait option. Its separation, wait and reply thresholds come from the 28 validation snapshots. Threshold selection charges two errors for a wrong spoken action and one for a miss or a wait/review swap. The interaction experiment adds three products of input features. Validation selected the linear ranker.

The held-out report measures reply, wait and review agreement separately. Its smoothed probabilities are estimates for the synthetic validation distribution. Contextual `Direction` returns no probability, and the existing replay calibration uses legacy replies only. Real audiences, host encoders and attribution quality require separate evaluation. The audience forecast remains a message-count input to pacing. See the [development benchmark](BENCHMARKS.md) and [host integration](GUIDE.md).
