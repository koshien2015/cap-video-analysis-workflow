# フォーム分析と精度評価

以下の例は macOS 用。Windows では `.venv/bin/form-view` を `.\.venv\Scripts\form-view.exe` のように読み替え、HTML はエクスプローラーから開く。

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
