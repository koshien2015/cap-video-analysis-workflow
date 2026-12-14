# cap-game-analysis

キャップ野球の試合動画から、次の3つを作る。

- 投球の区間
- 投手と打者の骨格（姿勢推定）
- 骨格を重ねた確認用の動画

指示書は `docs/pose_estimation/writing-block.md` と `cpu.md`（cap ワークスペース直下）。今は最初のマイルストーンの途中で、キャップの軌道、スコアブックとの照合、サーバーへの登録はまだ無い。

## 方針

- **AGPL を使わない**: 解析結果を外部に提供する予定があるので、Ultralytics（YOLO）には依存しない。人物検出は YOLOX、姿勢推定は RTMPose を使う。どちらも rtmlib（Apache-2.0）経由で、推論は ONNX Runtime で行う。
- **CPU でも GPU でも動く**: `--device cpu` と `--device cuda` を切り替えるだけで、パイプラインは変えない。CUDA に直接依存するコードは無い。
- **人の手作業を前提にしない**: 1球ずつの切り抜き、pose.json、manifest は、すべて動画から自動で作る。人が決めるのは、試合（またはカメラ）ごとの設定だけ。
- **動画、pose.json、結果はリポジトリに入れない**: 作業フォルダ `analysis-workspace/` は `.gitignore` 対象。

## 準備

FFmpeg（`ffmpeg` と `ffprobe`）を PATH に通しておく。Python は 3.11 か 3.12。

```bash
uv venv -p 3.12
uv pip install -e ".[cpu,dev]"     # CPU で動かす場合
uv pip install -e ".[cuda,dev]"    # NVIDIA GPU で動かす場合（cpu と同時には入れない）
```

重みは、初回の実行で `~/.cache/rtmlib/hub/checkpoints/` に取得される。

## 実行

```bash
analyze-game --video match.mp4 --game-id 123 \
  --config analysis-workspace/games/123/config.json \
  --out analysis-workspace/games/123
```

| 引数 | 内容 |
|---|---|
| `--stage detect\|pose\|verify\|render` | その工程まで実行する。既定は `render`（全部） |
| `--device cpu\|cuda\|cuda:0` | 推論の実行先。設定ファイルより優先する |
| `--inference-threads N`・`--ffmpeg-threads N` | 推論と FFmpeg のスレッド数 |
| `--render-only-pitches` | 投球と判定した区間だけ重ね描きする |

- 同じ動画と設定で実行し直すと、済んだ工程と区間は再利用する。途中で止めても、続きから動く。
- 設定を変えた場合は、影響を受ける工程だけやり直す。

### 試合ごとの設定（config.json）

範囲は、画面に対する比率 `[x, y, w, h]` で書く。カメラの位置が同じなら、試合をまたいで使い回せる。

```json
{
  "camera_view": "behind_pitcher",
  "activity_roi": [0.15, 0.15, 0.5, 0.85],
  "roles": {
    "pitcher_roi": [0.15, 0.6, 0.5, 0.4],
    "batter_roi": [0.5, 0.49, 0.35, 0.13]
  },
  "runtime": {"device": "cpu", "inference_threads": 2, "ffmpeg_threads": 2}
}
```

| 項目 | 内容 |
|---|---|
| `activity_roi` | 投球の動きを見る範囲。得点表示などの、動く画面の部品は外す |
| `roles.pitcher_roi`・`roles.batter_roi` | 投手と打者の足元が入る範囲。範囲の中で一番大きく写る人を、その役割にする |
| `activity`・`verify` | 検出と判定のしきい値。既定値は仮の値（`src/cap_game_analysis/config.py`） |
| `models` | 重みの URL かパス。`licence_checked` は、学習データの利用条件を確認したら `true` にする |

## 工程と出力

| 工程 | やること | 出力（作業フォルダの中） |
|---|---|---|
| detect | 範囲の中の3フレーム差分で動きの量を測り、普段より大きく続く区間を投球の候補にする。場面の切り替わり（編集の継ぎ目、カメラの切り替え）はまたがない | `detection/candidates.json`、`detection/activity.npy` |
| pose | 候補の区間だけ、全フレームで人物を検出し、姿勢を推定する。追跡 ID と範囲で投手と打者を決める。区間が終わるたびに書き出す | `pitches/pitch-NNNN/{pitcher,batter}.pose.json`、`pose.done.json` |
| verify | pose.json だけを読み、投手の手首の最高速度で投球かを判定する。推論しないので、しきい値を変えてもすぐやり直せる | `verdict.json`、`detection/pitch-events.json`、`manifest.json`、`reports/review.csv` |
| render | 骨格、追跡 ID、フレーム番号、時刻、判定、リリースの候補を元の映像に重ねる。区間ごとに、動き出し・リリース候補・区間の終わり近くの3コマを並べた画像も作る（投球かを人が見分けるため） | `pitches/pitch-NNNN/overlay.mp4`、`sheet.jpg` |

- フレーム番号は、動画を先頭から順にデコードした順（0始まり）で決める。時刻はパケットの PTS から取る。区間、pose.json、重ね描きは同じ番号を指す。
- `*.pose.json` は scoresheet-node（PR #104）の `schema_version: 1` と同じ形。番号と時刻は元の試合動画のもの。
  - 信頼度は 0〜1 に丸め、モデルの元の値は `raw_scores` に残す。
  - `track_id`、`box`、`box_score` は追加の項目で、PR #104 では読まれない。
- `reports/review.csv` は、人が正解を書き込むための一覧。`truth_is_pitch`、`truth_release_frame`、`memo` の欄は、実行し直しても消えない。
- `reports/index.html` は正解付けのページ。ブラウザで開き、区間ごとに「投球」「投球ではない」「分からない」を選んで、`CSV を書き出す` で保存した `truth.csv` を `reports/` に置く。選んだ内容はブラウザに残るので、途中でやめても続きから付けられる。
- `--evaluate` を付けて実行すると、`reports/truth.csv` と比べて適合率、再現率（判定・検出・通し）、F1、リリースのフレームのずれを `reports/evaluation.json` に書く。
- `reports/summary.json` には、工程ごとの時間、ピークメモリ、推論の実行環境（重みのハッシュ、スレッド数、実行先）を書く。

## 分かっている限界

- **投球かどうかの判定**: 投手の足首の上がり（胴長の0.8倍以上）と手首の最高速度（4.5 S/秒以上）の両方を満たせば投球とする。しきい値から±10%以内は要確認にする。
  - 投手の後ろから撮ると投げる腕が体に隠れ、手首だけでは取りこぼす。脚を上げる動きと投げた後の跳ねる動きで足首が大きく上がるので、足首も使う。
  - 手首の速さは、位置に3フレームの中央値をかけてから出し、続く3つの速さの中央値の最大を取る。点が1フレームだけ飛ぶ誤りを拾わないため。
  - しきい値は C1516（投手後方、未加工の12分半、97区間、うち投球35球）の前半48区間で決めた。後半49区間では F1 0.973（適合率0.947、再現率1.0）。手首の速さだけで判定した場合は、同じ後半で 0.80 だった。1本の動画の結果なので、撮り方や投手が変われば確かめ直す。
  - 牽制や、投げる真似のような動きとは区別できない場合がある。
- **動きの量の基準**: 動きの量のしきい値は、動画全体の中央値が基準。範囲の中が半分以上の時間で動いている映像では、候補が出ない。
- **役割の割り当て**: 範囲と枠の大きさで決めるので、打者の範囲に審判や捕手が重なると取り違えることがある。
- **重み**: 既定の重み（`body7`、`humanart`）の学習データの利用条件は、まだ確認していない。外部提供の前に確認する。
- **精度の評価**: 実動画の正解データでの評価（適合率、再現率、区間のずれ）は、まだしていない。

## テスト

```bash
.venv/bin/pytest -q --cov=cap_game_analysis
```

合成動画と偽の推論器で、全工程を通して確かめる。実際の重みを使うテストは、重みが手元にあるときだけ動く。
