# SodeYomi 0.4.1 — audience forecast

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
