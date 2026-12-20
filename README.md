# cap-game-analysis

キャップ野球の試合動画から、次の3つを作る。

- 投球の区間
- 投手と打者の骨格（姿勢推定）
- 骨格を重ねた確認用の動画

指示書は `docs/pose_estimation/writing-block.md` と `cpu.md`（cap ワークスペース直下）。スコアブックとの照合と、サーバーへの登録はまだ無い。

## 方針

- **AGPL を使わない**: 解析結果を外部に提供する予定があるので、Ultralytics（YOLO）には依存しない。人物検出は YOLOX、姿勢推定は RTMPose を使う。どちらも rtmlib（Apache-2.0）経由で、推論は ONNX Runtime で行う。
- **CPU でも GPU でも動く**: `--device cpu` と `--device cuda` を切り替えるだけで、パイプラインは変えない。CUDA に直接依存するコードは無い。
- **人の手作業を前提にしない**: 1球ずつの切り抜き、pose.json、manifest は、すべて動画から自動で作る。人が決めるのは、試合（またはカメラ）ごとの設定だけ。
- **動画、pose.json、結果はリポジトリに入れない**: 作業フォルダ `analysis-workspace/` は `.gitignore` 対象。

## 準備

FFmpeg（`ffmpeg` と `ffprobe`）を PATH に通しておく。Python は 3.11 か 3.12。

### macOS（CPU で動かす）

```bash
brew install ffmpeg uv
uv venv -p 3.12
uv pip install -e ".[cpu,dev]"
```

### Windows（NVIDIA GPU）

NVIDIA のドライバーを入れておく。CUDA と cuDNN は仮想環境の中に入るので、別に入れなくてよい。リポジトリのルートで、PowerShell から実行する。

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup-windows.ps1
```

FFmpeg、uv、Python の仮想環境、GPU 版の ONNX Runtime をまとめて入れ、最後に GPU で推論できるかを確かめる。足りないものだけを入れるので、更新を取り込んだ後も同じコマンドを実行する。GPU の無い PC では `-Cpu` を付ける。

| 最後の表示 | 意味 |
|---|---|
| `[OK] 推論: CUDAExecutionProvider` | GPU で動く |
| `[NG] 推論: CUDA を使えませんでした` | ドライバーが古い可能性がある。更新して、もう一度実行する |

解析は次のように動かす。

```powershell
$work = '.\analysis-workspace\games\c1517'
.\.venv\Scripts\analyze-game.exe --video .\C1517.MP4 --game-id c1517 `
  --config "$work\config.json" --out $work --device cuda:0
```

- 環境だけを確かめ直すときは `.\.venv\Scripts\check-env.exe --device cuda:0` を実行する。
- パッケージを手で入れ直すと、rtmlib が CPU 版の `onnxruntime` を連れてきて GPU 版を壊すことがある。そのときは、上のスクリプトをもう一度実行する。
- ONNX Runtime GPU は 1.26 系を使う。1.27 以降の PyPI の配布物は CUDA 13 向けに変わっている（[対応表](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html#requirements)）。

重みは、初回の実行で `~/.cache/rtmlib/hub/checkpoints/` に取得される。

## 新しい試合を解析する手順

1. **設定を用意する**。同じ体育館、同じカメラ位置で撮った試合の `config.json` をコピーする（下の「設定の例」）。
2. **範囲を確かめる**。`--preview` を付けて実行すると、解析はせずに、範囲を動画に重ねた画像 `reports/roi-preview.jpg` だけを作る。範囲がずれていれば `config.json` を直して、もう一度作る。
3. **解析する**。`--preview` を外して実行する。Mac の CPU では、動画の長さの約2倍の時間がかかる。
4. **正解を付ける**（精度を確かめるときだけ）。`reports/index.html` をブラウザで開き、区間ごとに投球かを選んで、`CSV を書き出す` で保存する。保存した `truth.csv` を `reports/` に置く。
5. **精度を出す**。`--evaluate` を付けて実行する。結果は `reports/evaluation.json` に書かれる。

```bash
analyze-game --video C1517.MP4 --game-id c1517 \
  --config analysis-workspace/games/c1517/config.json \
  --out analysis-workspace/games/c1517 --preview      # 2. 範囲の確認
analyze-game --video C1517.MP4 --game-id c1517 \
  --config analysis-workspace/games/c1517/config.json \
  --out analysis-workspace/games/c1517                # 3. 解析
```

| 引数 | 内容 |
|---|---|
| `--video`・`--game-id`・`--out` | 動画、scoresheet の試合 ID（今は記録だけ）、作業フォルダ。必須 |
| `--config` | 試合ごとの設定（config.json） |
| `--stage detect\|pose\|verify\|render` | その工程まで実行する。既定は `render`（全部） |
| `--preview` | 解析せず、範囲を重ねた画像だけを作る |
| `--evaluate` | `reports/truth.csv` と比べて精度を出す |
| `--device cpu\|cuda\|cuda:0` | 推論の実行先。設定ファイルより優先する |
| `--inference-threads N`・`--ffmpeg-threads N` | 推論と FFmpeg のスレッド数 |
| `--camera-view` | 撮影の向き。設定ファイルより優先する |
| `--render-only-pitches` | 投球と判定した区間だけ重ね描きする |

- 同じ動画と設定で実行し直すと、済んだ工程と区間は再利用する。途中で止めても、続きから動く。
- 設定を変えた場合は、影響を受ける工程だけやり直す。たとえば `verify` を変えたら、姿勢推定はやり直さず、判定から先だけやり直す。

## 設定（config.json）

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
- 投手も打者も、範囲の中で一番大きく写る人を選ぶ。`min_box_height`（画面の高さに対する比率）より小さい人は選ばない。

### 項目の一覧

| 項目 | 既定値 | 内容 |
|---|---|---|
| `camera_view` | `behind_pitcher` | 撮影の向き。`behind_pitcher`・`behind_catcher`・`side`・`front`・`other` |
| `activity_roi` | 画面全体 | 投球の動きを見る範囲 |
| `roles.pitcher_roi`・`roles.batter_roi` | なし | 投手と打者の範囲。書かない役割は骨格を取らない |
| `roles.min_box_height` | 0.08 | 役割に選ぶ人の枠の最小の高さ（画面の高さに対する比率） |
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
| render | 骨格、追跡 ID、フレーム番号、時刻、判定、リリースの候補を元の映像に重ねる。区間ごとに、動き出し・リリース候補・区間の終わり近くの3コマを並べた画像も作る（投球かを人が見分けるため） | `pitches/pitch-NNNN/overlay.mp4`、`sheet.jpg` |

- フレーム番号は、動画を先頭から順にデコードした順（0始まり）で決める。時刻はパケットの PTS から取る。区間、pose.json、重ね描きは同じ番号を指す。
- `*.pose.json` は scoresheet-node（PR #104）の `schema_version: 1` と同じ形。番号と時刻は元の試合動画のもの。
  - 信頼度は 0〜1 に丸め、モデルの元の値は `raw_scores` に残す。
  - `track_id`、`box`、`box_score` は追加の項目で、PR #104 では読まれない。
- `reports/review.csv` は、人が正解を書き込むための一覧。`truth_is_pitch`、`truth_release_frame`、`memo` の欄は、実行し直しても消えない。
- `reports/index.html` は正解付けのページ。ブラウザで開き、区間ごとに「投球」「投球ではない」「分からない」を選んで、`CSV を書き出す` で保存した `truth.csv` を `reports/` に置く。選んだ内容はブラウザに残るので、途中でやめても続きから付けられる。
- `--evaluate` を付けて実行すると、`reports/truth.csv` と比べて適合率、再現率（判定・検出・通し）、F1、リリースのフレームのずれを `reports/evaluation.json` に書く。
- リリースの候補は `detection/pitch-events.json` の `evidence` に入る。`release_frame_candidate`（フレーム）、`release_confidence`、`release_missing_reason`（出せなかった理由）、`throwing_hand_estimate`（骨格から推定した投げる手）の4つ。
- `reports/summary.json` には、工程ごとの時間、ピークメモリ、推論の実行環境（重みのハッシュ、スレッド数、実行先）を書く。

## リリースの正解付けと評価

`render` まで済んだ作業フォルダがあればよく、元の試合動画は要らない。

```bash
.venv/bin/label-release --out analysis-workspace/games/c1516             # 1. ページを作る
open analysis-workspace/games/c1516/reports/release.html                 # 2. リリースのコマを押し、CSV を書き出す
mv ~/Downloads/release-truth.csv analysis-workspace/games/c1516/reports/ # 3. CSV を置く
.venv/bin/label-release --out analysis-workspace/games/c1516 --evaluate  # 4. ずれを出す
```

- 1本につき20球を、試合の全体から均等に選ぶ。球数は `--limit` で変える。
- 正解は「キャップが手を離れた最初のコマ」とする。自動の候補は、答えが引きずられないよう表示しない。
- 結果は `reports/release-evaluation.json` に書く。`median_signed_error` が負なら、候補は正解より早い。

## 1球ごとの結果の入力と、スイングの判定の評価

`render` まで済んだ作業フォルダがあればよく、元の試合動画は要らない。

```bash
.venv/bin/label-pitches --out analysis-workspace/games/c1516             # 1. ページを作る
open analysis-workspace/games/c1516/reports/pitches.html                 # 2. 球ごとに結果を選び、CSV を書き出す
mv ~/Downloads/pitch-results-c1516.csv \
  analysis-workspace/games/c1516/reports/pitch-results.csv               # 3. CSV を置く
.venv/bin/label-pitches --out analysis-workspace/games/c1516 --evaluate  # 4. 判定と比べる
```

- 結果は、見送りストライク、ボール、空振り、ファウル、打球（アウト）、打球（安打）、死球、打者なし、分からない、から選ぶ。
- 球種は任意。番号は scoresheet の `lib/constants/breakingBall.ts` と同じ。
- 自動の判定は、答えが引きずられないようページに表示しない。
- 比べた結果は `reports/swing-evaluation.json` に書く。

## フォームの一覧

投手ごとに、フォームの数値を球種と結果に並べて見る。`analyze-game` の実行時に自動で作る。結果や投手の設定を直した後は、次のコマンドで作り直す。

```bash
.venv/bin/form-report --out analysis-workspace/games/c1516
open analysis-workspace/games/c1516/reports/form.html
```

- 表計算ソフト用の `reports/form.csv` も同時に作る。
- 球種と結果は、`label-pitches` で入力した `reports/pitch-results.csv` から取る。
- 投手が複数いる試合では、作業フォルダの `config.json` に、投げ始めの区間を書く。表と裏で入れ替わる場合は、そのたびに1行書く。

```json
"pitchers": [
  {"name": "13番", "from_pitch": "pitch-0001"},
  {"name": "7番", "from_pitch": "pitch-0032"}
]
```

| 数値 | 意味（胴の長さを1とする） |
|---|---|
| リリース時の手首の高さ | 腰から手首までの高さ |
| 腰の沈み | リリース前の1秒で腰が下がった量 |
| 頭の移動（横、上下） | リリース前の1秒で頭が動いた幅 |

計算の方法は scoresheet-node の PR #104 と同じで、62球の248個の値が一致することを確かめた。区間だけが違い、PR #104 は投球後の歩きまで含める。

## フォームの見比べ

2つの組（球種、またはストライクとボール）のフォームを、映像と骨格で見比べる。リリースの瞬間と体の大きさを揃えて並べる。元の試合動画は要らない。

```bash
.venv/bin/form-view --out analysis-workspace/games/c1516
open analysis-workspace/games/c1516/reports/form-view.html
```

- 左右に1球ずつの映像、中央に骨格の重ね合わせを出す。太い線が組の中央値、細い線が1球。
- 下のグラフは、投げない手の高さ、投げる手の高さ、体の傾きの推移。
- 結果や球種を直した後は作り直す。`analyze-game` では自動で作らない。
- 手が体に隠れるコマでは、骨格が別の場所を指すことがある。グラフが急に跳ねる所は映像で確かめる。

## 投手のまとめ（SQLite）

全試合を1つの SQLite にまとめ、投手1人につき1ページを作る。

```bash
.venv/bin/form-view --out analysis-workspace/games/c1516   # 映像も載せるなら、試合ごとに先に実行する
.venv/bin/pitcher-report                                   # analysis-workspace/cap.sqlite と pitchers/*.html を作る
```

ページは次の3つの問いに答える。

| 問い | 答え方 | 要る球数 |
|---|---|---|
| 球種の差は、いつ出るか | 手の高さと体の傾きに、偶然では説明しにくい差が出始める時点 | 5球以上の球種が2つ |
| 同じ形で投げられているか | 球種ごとのばらつきと、大きく外れた球 | 1球種につき5球（外れた球は、1試合に8球） |
| 投げるうちに形が変わるか | 投げた順との関係 | 球種を入力した球が12球 |

- 試合の `config.json` に `pitchers` を書いたものだけを集計する。`person` に同じ名前を書いた投手は、試合をまたいで1人にまとめる。書かなければ、試合ごとに別の投手になる。
- 試合の日付と会場は、`game` に書く（任意）。

```json
"pitchers": [{"name": "1番", "from_pitch": "pitch-0001", "person": "yamada"}],
"game": {"played_on": "2026-12-20", "venue": "会場の名前"}
```

- カメラの位置は試合ごとに違うので、比べるのは同じ試合の球どうしだけにしている。
- 球種の差には、投げ分けに必要な動作も含まれる。直すべき点とは限らない。
- 元のデータは作業フォルダの骨格と CSV で、SQLite は実行のたびに作り直す。SQLite に直接書き込んだ内容は消える。

| 表 | 中身 |
|---|---|
| `games` | 試合。動画の識別子、日付、会場、カメラの位置、fps |
| `pitchers` | 投手 |
| `pitches` | 投球。試合、投手、投げた順、球種、結果、リリースの時刻 |
| `metrics` | 数値。1行に1つ。`at_sec` はリリースからの秒で、1球に1つの値なら空。`version` は計算方法の版 |

## キャップの軌道

元の試合動画が要る。学習モデルは使わない。

```bash
.venv/bin/track-cap --video C1516.MP4 --out analysis-workspace/games/c1516   # 1. 軌道を追い、ページを作る
open analysis-workspace/games/c1516/reports/cap.html                         # 2. 球ごとに正誤を選び、CSV を書き出す
mv ~/Downloads/cap-truth-c1516.csv \
  analysis-workspace/games/c1516/reports/cap-truth.csv                       # 3. CSV を置く
.venv/bin/track-cap --out analysis-workspace/games/c1516 --evaluate          # 4. 正誤を数える
```

- 軌道は `pitches/pitch-NNNN/cap.json` に書く。座標は画面上の位置（px）で、実際の距離や球速ではない。
- `score` と `runner_up`（2番目の候補の点）が近い球は、誤りの可能性が高い。

## 分かっている限界

- **キャップの軌道**: `captrack/0.1` を人が確かめた結果、キャップが見えた57球（C1516 と C1517）のうち40球が正解だった。`0.2` では、逆にたどると投げた手に戻る列だけを残すようにした。`0.2` の正誤は、まだ人が確かめていない。
  - 打者が振った球と、白い靴や服の前を通る球で失敗しやすい。C1516 では、ボールの球はほぼ追えたが、ストライクとファウルの11球は `0.1` で3球しか追えなかった。追えた球だけで集計すると、ボールに偏る。
  - 白っぽいキャップ、固定カメラ、1920x1080 の映像を前提にしている。

- **スイングの判定**: 補助として使い、結果は人の入力を正とする。リリース後に、0.2秒の間で手が胴長の1.1倍以上動いたら「振った」とする。
  - 正解を見る前に決めた0.8倍では、51球中40球が正解だった。主な誤りは、見送った後にバットを下ろす動きをスイングと数えたこと。
  - 1.1倍にすると47球が正解になるが、同じ51球を見て決めた値なので、別の試合ではこれより下がる可能性がある。
  - 途中で止めたスイングや、投手の足が打者に重なった球は取りこぼす。
- **打者の有無**: 脚の伸び具合で、立った打者としゃがんだ捕手を分ける。打者がいないときに、立っている審判を打者とみなす場合がある。

- **リリースの候補**: 投げる手が後ろから打者の方向へ大きく出て、伸び切ったフレームを候補にする。人が付けた正解と比べると、C1516 は20球すべてが±1フレーム以内、C1517 は20球のうち18球が±1フレーム以内で、最大のずれは2フレーム、1球は投球が区間の端で切れて候補なし。条件もこの2本を見ながら決めたので、別の試合での精度はまだ分からない。左投げの実映像でも試していない。
- **リリース時の関節の角度**: 30fps の映像では、球ごとの比較に使わない。1フレームずれると肘の角度が15〜57度（中央値）変わり、球ごとのばらつき（標準偏差29〜48度）と区別しにくい。
- **踏み出し足の着地**: 出さない。投手の後ろからの映像では足が軸足に隠れ、空中の足を着地と取り違えた。

- **投球かどうかの判定**: 投手の足首の上がり（胴長の0.8倍以上）と手首の最高速度（4.5 S/秒以上）の両方を満たせば投球とする。しきい値から±10%以内は要確認にする。
  - 投手の後ろから撮ると投げる腕が体に隠れ、手首だけでは取りこぼす。脚を上げる動きと投げた後の跳ねる動きで足首が大きく上がるので、足首も使う。
  - 手首の速さは、位置に3フレームの中央値をかけてから出し、続く3つの速さの中央値の最大を取る。点が1フレームだけ飛ぶ誤りを拾わないため。
  - しきい値は C1516（投手後方、未加工の12分半、97区間、うち投球35球）の前半48区間で決めた。後半49区間では F1 0.973（適合率0.947、再現率1.0）。手首の速さだけで判定した場合は、同じ後半で 0.80 だった。1本の動画の結果なので、撮り方や投手が変われば確かめ直す。
  - 牽制や、投げる真似のような動きとは区別できない場合がある。
- **動きの量の基準**: 動きの量のしきい値は、動画全体の中央値が基準。範囲の中が半分以上の時間で動いている映像では、候補が出ない。
- **役割の割り当て**: 範囲と枠の大きさで決めるので、打者の範囲に審判や捕手が重なると取り違えることがある。
- **重み**: 既定の重み（`body7`、`humanart`）の学習データの利用条件は、まだ確認していない。外部提供の前に確認する。

## テスト

```bash
.venv/bin/pytest -q --cov=cap_game_analysis
```

合成動画と偽の推論器で、全工程を通して確かめる。実際の重みを使うテストは、重みが手元にあるときだけ動く。
