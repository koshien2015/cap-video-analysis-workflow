# 新しい試合を解析する手順

1. **設定を用意する**。同じ体育館、同じカメラ位置で撮った試合の `config.json` をコピーする（下の「設定の例」）。
2. **範囲を確かめる**。`--preview` を付けて実行すると、解析はせずに、範囲を動画に重ねた画像 `reports/roi-preview.jpg` だけを作る。範囲がずれていれば `config.json` を直して、もう一度作る。
3. **解析する**。`--preview` を外して実行する。所要時間は PC の性能や映像によって変わる。
4. **正解を付ける**（精度を確かめるときだけ）。`reports/index.html` をブラウザで開き、区間ごとに投球かを選んで、`CSV を書き出す` で保存する。保存した `truth.csv` を `reports/` に置く。
5. **精度を出す**。`--evaluate` を付けて実行する。結果は `reports/evaluation.json` に書かれる。

```bash
uv run --no-sync analyze-game --video C1517.MP4 --game-id c1517 \
  --config analysis-workspace/games/c1517/config.json \
  --out analysis-workspace/games/c1517 --preview      # 2. 範囲の確認
uv run --no-sync analyze-game --video C1517.MP4 --game-id c1517 \
  --config analysis-workspace/games/c1517/config.json \
  --out analysis-workspace/games/c1517                # 3. 解析
```

| 引数 | 内容 |
|---|---|
| `--video`・`--game-id`・`--out` | 動画、scoresheet の試合 ID（今は記録だけ）、作業フォルダ。必須 |
| `--config` | 試合ごとの設定（config.json） |
| `--stage detect\|pose\|verify\|render` | その工程まで実行する。既定は `render`（全部） |
| `--preview` | 解析せず、範囲を重ねた画像だけを作る |
| `--evaluate` | 人が確かめた投球かどうかと比べて精度を出す |
| `--device cpu\|cuda\|cuda:0` | 推論の実行先。設定ファイルより優先する |
| `--inference-threads N`・`--ffmpeg-threads N` | 推論と FFmpeg のスレッド数 |
| `--camera-view` | 撮影の向き。設定ファイルより優先する |
| `--render-only-pitches` | 投球と判定した区間だけ動画と3コマ画像を作る。全候補に正解を付けるときは省く |

- 同じ動画と設定で実行し直すと、済んだ工程と区間は再利用する。途中で止めても、続きから動く。
- アプリの「解析する」も、同じ `analyze-game` を動かす。登録したときに NVIDIA GPU が使えれば、`runtime.device` は `cuda:0` になる。
- 設定を変えた場合は、影響を受ける工程だけやり直す。たとえば `verify` を変えたら、姿勢推定はやり直さず、判定から先だけやり直す。

## 設定（config.json）

アプリの「撮影範囲」の画面と、試合の画面の「投手」で決めると、このファイルに書かれる。画面に無い項目（`verify`、`runtime` など）は手で書き、画面で保存しても残る。保存する前の内容は `config.previous.json` に1つだけ控える。

投球かどうか、結果、キャップの位置などの入力がある試合では、`activity_roi` を画面から変えられない。投球の番号がずれ、入力が別の球に付くため。

### 設定の例

C1516 と C1517（体育館、投手の後ろから固定カメラ、1920x1080）で使った設定。

```json
{
  "camera_view": "behind_pitcher",
  "activity_roi": [0.0, 0.52, 0.8, 0.48],
  "roles": {
    "pitcher_roi": [0.05, 0.65, 0.75, 0.35],
    "batter_roi": [0.5, 0.48, 0.35, 0.14],
    "min_box_height": 0.08
  },
  "runtime": {"device": "cpu", "inference_threads": 4, "ffmpeg_threads": 4}
}
```

書いていない項目は既定値になる。知らない項目を書くとエラーで止まる（綴りの誤りに気づけるように）。

### 範囲（ROI）の決め方

範囲は、画面に対する比率 `[x, y, w, h]`（左上の x、左上の y、幅、高さ）で書く。`--preview` の画像に 0.1 刻みの目盛りが入るので、それを見て決める。人がどの範囲にいるかは、**足元**（人の枠の下辺の中点）で判断する。

| 項目 | 決め方 | 外れたときに起きること |
|---|---|---|
| `roles.pitcher_roi` | 投手が投げるときに立つ位置の足元を、すべて含める。投手によって立ち位置が左右に違うので、広めに取る | 範囲の外に立つ投手は骨格が取れず、投球を取りこぼす |
| `roles.batter_roi` | 打者の足元は含めて、その奥にいる審判の足元は含めない。右打者と左打者の両方の立ち位置を含める | 審判や捕手を打者と取り違える |
| `activity_roi` | 投手の下半身（脚を上げる動き）が入る高さにする。打者や捕手の動き、得点表示などの画面の部品は外す | 打者の素振りなどで候補が増える（判定で外れるが、時間が延びる） |

- `pitcher_roi` と `batter_roi` は重ねない。重なると、同じ人が両方の範囲に入る。
- 投手も打者も、範囲の中で一番大きく写る人を選ぶ。`min_box_height`（画面の短い辺に対する比率）より小さい人は選ばない。
- 縦撮りの動画は、見るときの向き（1080x1920）で扱う。スマホの動画には、横倒しの画素と回転の印が入っているが、読むときに起こす。範囲も位置も、起こした画面に対する比率で書く。
- 縦と横の映像の間では、範囲と位置を写せない。比率の元になる画面の形が違うため。

### 項目の一覧

| 項目 | 既定値 | 内容 |
|---|---|---|
| `camera_view` | `behind_pitcher` | 撮影の向き。`behind_pitcher`・`behind_catcher`・`side`・`front`・`other` |
| `activity_roi` | 画面全体 | 投球の動きを見る範囲 |
| `roles.pitcher_roi`・`roles.batter_roi` | なし | 投手と打者の範囲。書かない役割は骨格を取らない |
| `roles.min_box_height` | 0.08 | 役割に選ぶ人の枠の最小の高さ（画面の短い辺に対する比率。横の映像なら画面の高さ、縦なら画面の幅） |
| `activity.pre_sec`・`activity.post_sec` | 1.0・1.5 | 動き出しの前と、動きが収まった後に足す余白（秒） |
| `activity.max_window_sec` | 6.0 | 1区間の最長（秒） |
| `activity.merge_gap_sec` | 1.5 | これより短い間隔の動きは、同じ区間にまとめる（秒） |
| `activity.threshold_factor`・`activity.min_activity_px` | 2.0・20 | 動きの量のしきい値（動画全体の中央値の何倍か、と最小値） |
| `activity.cut_mean_diff` | 35 | 画面全体がこれ以上変わったら、場面の切り替わりとみなす |
| `verify.min_ankle_lift` | 0.8 | 投球とみなす足首の上がり（胴長の何倍か） |
| `verify.min_wrist_speed` | 4.5 | 投球とみなす手首の最高速度（胴長毎秒） |
| `verify.review_band` | 0.1 | しきい値からこの割合以内を要確認にする |
| `models.detector`・`models.pose` | rtmlib の YOLOX-m・RTMPose-m | 重みの URL かパス |
| `models.licence_checked` | false | 重みの学習データの利用条件を確認したら true にする |
| `runtime.device` | cpu | `cpu` か `cuda`（`cuda:0` など） |
| `runtime.inference_threads`・`runtime.ffmpeg_threads` | 2・2 | 推論と FFmpeg のスレッド数 |

- `verify` のしきい値は、C1516 で決めて、C1517 で確かめた値（F1 0.973 と 0.982）。撮り方が大きく違う映像では、正解を付けて確かめ直す。
- `activity` の値は、まだ調整していない。

## 工程と出力

| 工程 | やること | 出力（作業フォルダの中） |
|---|---|---|
| detect | 範囲の中の3フレーム差分で動きの量を測り、普段より大きく続く区間を投球の候補にする。場面の切り替わり（編集の継ぎ目、カメラの切り替え）はまたがない | `detection/candidates.json`、`detection/activity.npy` |
| pose | 候補の区間だけ、全フレームで人物を検出し、姿勢を推定する。追跡 ID と範囲で投手と打者を決める。区間が終わるたびに書き出す | `pitches/pitch-NNNN/{pitcher,batter}.pose.json`、`pose.done.json` |
| verify | pose.json だけを読み、投手の足首の上がりと手首の最高速度で投球かを判定し、リリースの候補を出す。打者の手の動きから、振ったかも推定する。推論しないので、しきい値を変えてもすぐやり直せる | `verdict.json`、`detection/pitch-events.json`、`manifest.json`、`reports/review.csv` |
| render | 区間ごとに、元の映像のままの動画を切り出す。骨格と軌道は、アプリが見るときに重ねる。動き出し・リリース候補・区間の終わり近くの3コマに骨格を重ねて並べた画像も作る（投球かを人が見分けるため） | `pitches/pitch-NNNN/clip.mp4`、`sheet.jpg` |
| cap（アプリの解析だけ） | キャップの軌道と、捕手が捕ったコマを求める。`track-cap` と同じ | `reports/cap-auto.csv`、`reports/catch.json`、`reports/cap-frames/` |

- 前の版で解析した試合には、骨格を描き込んだ `overlay.mp4` がある。そのまま見られるが、骨格は消せない。もう一度解析すると、姿勢の推定はやり直さずに `clip.mp4` へ切り出し直し、`overlay.mp4` を消す。元の試合動画が要る。
- フレーム番号は、動画を先頭から順にデコードした順（0始まり）で決める。時刻はパケットの PTS から取る。区間、pose.json、1球ごとの動画は同じ番号を指す。
- `*.pose.json` は scoresheet-node（PR #104）の `schema_version: 1` と同じ形。番号と時刻は元の試合動画のもの。
  - 信頼度は 0〜1 に丸め、モデルの元の値は `raw_scores` に残す。
  - `track_id`、`box`、`box_score` は追加の項目で、PR #104 では読まれない。
- `reports/review.csv` は、人が正解を書き込むための一覧。`truth_is_pitch`、`truth_release_frame`、`memo` の欄は、実行し直しても消えない。
- `reports/index.html` は正解付けのページ。ブラウザで開き、区間ごとに「投球」「投球ではない」「分からない」を選んで、`CSV を書き出す` で保存した `truth.csv` を `reports/` に置く。選んだ内容はブラウザに残るので、途中でやめても続きから付けられる。
- `--evaluate` を付けて実行すると、`reports/truth.csv` と比べて適合率、再現率（判定・検出・通し）、F1、リリースのフレームのずれを `reports/evaluation.json` に書く。
- リリースの候補は `detection/pitch-events.json` の `evidence` に入る。`release_frame_candidate`（フレーム）、`release_confidence`、`release_missing_reason`（出せなかった理由）、`throwing_hand_estimate`（骨格から推定した投げる手）の4つ。
- `reports/summary.json` には、工程ごとの時間、ピークメモリ、推論の実行環境（重みのハッシュ、スレッド数、実行先）を書く。
