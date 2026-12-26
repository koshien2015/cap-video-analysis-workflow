# フォーム分析と精度評価

コマンドは、リポジトリのルートで実行する。Windows、macOS、Linux で同じ。作られた HTML は、ブラウザで開く。

## フォームの一覧

投手ごとに、フォームの数値を球種と結果に並べて見る。`analyze-game` の実行時に自動で作る。結果や投手の設定を直した後は、次のコマンドで作り直す。

```bash
uv run --no-sync form-report --out analysis-workspace/games/c1516
# analysis-workspace/games/c1516/reports/form.html をブラウザで開く
```

- 表計算ソフト用の `reports/form.csv` も同時に作る。
- 球種と結果は、アプリか `label-pitches` で入力したものを使う。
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
uv run --no-sync form-view --out analysis-workspace/games/c1516
# analysis-workspace/games/c1516/reports/form-view.html をブラウザで開く
```

- 左右に1球ずつの映像、中央に骨格の重ね合わせを出す。太い線が組の中央値、細い線が1球。
- 下のグラフは、投げない手の高さ、投げる手の高さ、体の傾きの推移。
- 結果や球種を直した後は作り直す。`analyze-game` では自動で作らない。
- 手が体に隠れるコマでは、骨格が別の場所を指すことがある。グラフが急に跳ねる所は映像で確かめる。

## 分析画面（dashboard）

全試合を、絞り込みのできる1つのページにまとめる。試合や大会の前に、投手の比較、コース、球種ごとの結果、軌道、フォームとボールの関係を見るためのもの。

```bash
uv run --no-sync dashboard     # analysis-workspace/dashboard/index.html を作る
```

- `config.json` に `pitchers` を書いた試合が対象。`team` に `own`（自チーム）か `opponent`（相手）を書くと、チームで絞り込める。

```json
"pitchers": [{"name": "1番", "from_pitch": "pitch-0001", "person": "yamada", "team": "own"}]
```

- 結果や球種が未入力でも、キャップの位置を読む前でも、ある分だけを出す。足りないものは「データの状況」に出る。
- 割合の分母が10球未満なら「まだ判断できない」とする。分からない球は分母に入れない。
- コース、軌道、フォームの数値は推定。軌道は、リリースから `marks.arrival_sec` でベースに届くとみなした形で、曲がりや落ちの大きさは測れない。
- 映像から求めた平均球速は `cap.sqlite` の `pitches.mean_kmh` に入り、試合の画面と球種ごとの集計に、スピードガンの初速とは別の欄で出る。求め方は下の「捕球のコマと平均球速」。
- フォームとボールの関係は、投手ごとに全試合で計算し、比べるのは同じ試合・同じ球種の球どうしに限る。次をすべて満たすと「関係がありそう」とする。
  - 結果が分かる球が20球以上で、ボールとそれ以外が5球以上ずつある。
  - 6つの数値を試した分を織り込んだ、偶然で出る確率が5%未満。
  - リリースが1コマずれたときの変化が、球ごとのばらつきより小さい。
- `index.html` だけを渡しても、映像以外は動く。選手の名前、骨格、結果が入っているので、渡す相手に注意する。
- 画面は、同じ場所にできる `dashboard.json` と同じデータだけで動く。

## 入力の保存（inputs.sqlite）

人が入力したものは `analysis-workspace/inputs.sqlite` に置く。**原本なので消さない。** アプリの「試合」の画面は、ここへ直接保存する。前からある入力のページが書き出した CSV も、`reports/` に置けば、次にどれかのコマンドを実行したときに取り込む。

| CSV | 中身 |
|---|---|
| `truth.csv` | 投球かどうか |
| `pitch-results.csv` | 結果、球種、メモ |
| `release-fixes.csv` | リリースの直し |
| `pitch-speeds.csv` | スピードガンの球速（`pitch_id,kmh`。20〜200）。分かる球だけ |
| `cap-points.csv` | 読み取ったキャップの位置 |
| `catch-fixes.csv` | 捕球のコマの直し（`pitch_id,catch_frame`）。空欄は「捕球なし」 |

```bash
uv run --no-sync inputs                    # 試合ごとの入力の件数を見る
uv run --no-sync inputs --export 控え       # 試合ごとの CSV に書き出す。reports に置けば、そのまま取り込める
```

- 取り込むのは、前に取り込んだときから中身が変わった CSV だけ。CSV の中身で、その試合の同じ種類の入力をまるごと置き換える。
- 取り込んだ後に CSV を消しても、入力は残る。入力を消したいときは、見出しの行だけの CSV を置く。
- CSV と SQLite の両方が直されているときは、どちらも変えずに止まる。CSV を使うなら `inputs --take-csv 試合` を実行する。
- 試合は作業フォルダの名前で見分ける。フォルダの名前を変えるときは、先に `--export` で書き出し、新しい名前の `reports/` に置く。
- `games` の外に置いた試合は、その作業フォルダの中の `inputs.sqlite` に入る。
- 球速は結果と別の表に置くので、`pitch-results.csv` を取り込み直しても消えない。コースと軌道の計算には使わない。
- `analyze-game` と `label-pitches` の `--evaluate` は、ここの入力と比べる。候補に入らなかった投球の数（`missed`）と、`truth.csv` のリリースの正解は CSV だけにあり、CSV が無ければ、検出の再現率は空になる。
- 版が上がったときは、上げる前の控えを `inputs.v2.sqlite` のように残す。上げた後は、前の版のプログラムでは開けない。

## 打席とカウント（at-bats）

投球を打席に分け、打者とカウントを付ける。投球の結果を先に入力する。

```bash
uv run --no-sync scorebook-link --out analysis-workspace/games/tiny-setagaya-b-1bottom \
  --game https://cap-scorebook.com/game/... --half bottom --inning 1        # 1. スコアブックと結び付ける（任意）
uv run --no-sync at-bats --out analysis-workspace/games/tiny-setagaya-b-1bottom    # 2. 打席の一覧を見る
```

- `--half` は映像に写っている攻撃（`top` は表、`bottom` は裏）、`--inning` は映像の最初の回。1本の動画で攻守が入れ替わるときは、入れ替わるたびに `--from-pitch pitch-NNNN` を付けて実行する。
- スコアブックからは読むだけで、送るのは試合 ID だけ。読んだ記録は `inputs.sqlite` に控えるので、集計のときは通信しない。結び付けは `--unlink` で外す。
- 1球ごとの記録がある試合では、結果も球種も入力していない球を、スコアブックの記録で埋める。人の入力は書き換えない。
- 打者の左右は映像からの推定を使う。スコアブックの左右は登録の初期値が左なので、「左」は未設定のことがある。

| 状態 | 意味 |
|---|---|
| 一致 | 結果の並びがスコアブックと矛盾しない |
| 要確認 | 投球の抜け、結果の食い違い、打者の左右の食い違いのどれかがありそう |
| 確認済み | 始まりと終わりの両方を、アプリで人が決めた |
| 仮 | スコアブックが無く、カウントだけで区切った |

区切りの直しは、アプリの試合の画面の「打席の区切り」で行う。直しは「この球から打席が始まる、打者は誰」という形で `inputs.sqlite` に残り、残りの球は、それを守る中で最も矛盾の少ない形に割り当て直す。別の試合か表裏に結び付け直すと、打者は忘れ、区切りだけを残す。

一覧の `2-1` は、投げる前のボール2・ストライク1。`?` は、抜けがありそうで決められないカウント。

**「一致」でも、投球の抜けをすべて見つけられるわけではない。** 打席の結果だけの記録では、途中のボールが1球抜けても矛盾が出ない。投球の間隔が長い打席も疑うようにしてあるが、TINY 戦の2本から1球ずつ抜いた50通りのうち、5通りは誤った打席に割り当てても気づかず、8通りは割り当ては正しいが抜けに気づかなかった。この基準は同じ映像を見て決めたので、ほかの試合ではもっと多い可能性がある。

## 投手のまとめ（SQLite）

全試合を1つの SQLite にまとめ、投手1人につき1ページを作る。

```bash
uv run --no-sync form-view --out analysis-workspace/games/c1516   # 映像も載せるなら、試合ごとに先に実行する
uv run --no-sync pitcher-report                                   # analysis-workspace/cap.sqlite と pitchers/*.html を作る
```

ページは次の3つの問いに答える。

| 問い | 答え方 | 要る球数 |
|---|---|---|
| 球種の差は、いつ出るか | 手の高さと体の傾きに、偶然では説明しにくい差が出始める時点 | 5球以上の球種が2つ |
| 同じ形で投げられているか | 球種ごとのばらつきと、大きく外れた球 | 1球種につき5球（外れた球は、1試合に8球） |
| 投げるうちに形が変わるか | 投げた順との関係 | 球種を入力した球が12球 |

- 試合の `config.json` に `pitchers` を書いたものだけを集計する。`person` に同じ名前を書いた投手は、試合をまたいで1人にまとめる。書かなければ、試合ごとに別の投手になる。
- 試合の日付と会場は、アプリの試合の一覧で決める。アプリで試合を直していない映像では、`config.json` の `game` を使う（任意）。

```json
"pitchers": [{"name": "1番", "from_pitch": "pitch-0001", "person": "yamada"}],
"game": {"played_on": "2026-12-20", "venue": "会場の名前"}
```

- カメラの位置は試合ごとに違うので、比べるのは同じ試合の球どうしだけにしている。
- 球種の差には、投げ分けに必要な動作も含まれる。直すべき点とは限らない。
- `cap.sqlite` は、作業フォルダの骨格と `inputs.sqlite` から実行のたびに作り直す。直接書き込んだ内容は消える。

| 表 | 中身 |
|---|---|
| `games` | 映像1本。動画の識別子、試合の名前、試合の何本目の映像か、日付、会場、カメラの位置、fps |
| `pitchers` | 投手 |
| `pitches` | 投球。試合、投手、投げた順、球種、結果、リリースの時刻、打席、何球目か、投げる前のカウント |
| `at_bats` | 打席。回、打者、左右、結果、状態 |
| `metrics` | 数値。1行に1つ。`at_sec` はリリースからの秒で、1球に1つの値なら空。`version` は計算方法の版 |
| `courses` | コース、ゾーンの目安、打者の左右。`marks` を書いた試合だけ |
| `trajectory` | キャップの位置と、推定した左右・高さ |

## リリースの正解付けと評価

`render` まで済んだ作業フォルダがあればよく、元の試合動画は要らない。

```bash
uv run --no-sync label-release --out analysis-workspace/games/c1516             # 1. ページを作る
open analysis-workspace/games/c1516/reports/release.html                 # 2. リリースのコマを押し、CSV を書き出す
mv ~/Downloads/release-truth.csv analysis-workspace/games/c1516/reports/ # 3. CSV を置く
uv run --no-sync label-release --out analysis-workspace/games/c1516 --evaluate  # 4. ずれを出す
```

- 1本につき20球を、試合の全体から均等に選ぶ。球数は `--limit` で変える。
- 正解は「キャップが手を離れた最初のコマ」とする。自動の候補は、答えが引きずられないよう表示しない。
- 結果は `reports/release-evaluation.json` に書く。`median_signed_error` が負なら、候補は正解より早い。
- 正解は評価にだけ使う。集計に使うリリースは変わらない。

## リリースのコマを直す

アプリの「試合」の画面で、コマ送りしながら直せる。次は、全部のコマを並べて選ぶ前からの方法。

自動の候補が大きく外れた球だけ、集計に使うコマを手で直す。元の試合動画は要らない。

```bash
uv run --no-sync label-release --out analysis-workspace/games/c1516 --fix pitch-0010 pitch-0013  # 1. ページを作る
open analysis-workspace/games/c1516/reports/release-fix.html                              # 2. コマを押し、CSV を書き出す
mv ~/Downloads/release-fixes.csv analysis-workspace/games/c1516/reports/                  # 3. CSV を置く
uv run --no-sync dashboard                                                                       # 4. 集計をやり直す
```

- 投げる腕が前へ伸び切ったコマを選ぶ。自動の候補と同じ基準で、正解付けの「キャップが手を離れた最初のコマ」とは違う。
- 青い点線が自動の候補。「自動の候補に戻す」を押すと直しを取り消す。
- 前に直した球は、ページに出していなくても、書き出す CSV に引き継ぐ。
- フォーム、コース、分析画面、`track-cap` が直したコマを使う。`--evaluate` は、自動の候補の精度を測るため使わない。
- 直した球のコースを読むには、`cap-sheet` で画像を作り直す。

## 1球ごとの結果の入力と、スイングの判定の評価

入力はアプリの「試合」の画面が早い。下の1〜3は、アプリを使わないときの方法。4の評価は、どちらで入力しても使える。

`render` まで済んだ作業フォルダがあればよく、元の試合動画は要らない。

```bash
uv run --no-sync label-pitches --out analysis-workspace/games/c1516             # 1. ページを作る
open analysis-workspace/games/c1516/reports/pitches.html                 # 2. 球ごとに結果を選び、CSV を書き出す
mv ~/Downloads/pitch-results-c1516.csv \
  analysis-workspace/games/c1516/reports/pitch-results.csv               # 3. CSV を置く
uv run --no-sync label-pitches --out analysis-workspace/games/c1516 --evaluate  # 4. 判定と比べる
```

- 結果は、見送りストライク、ボール、空振り、ファウル、打球（アウト）、打球（安打）、死球、打者なし、分からない、から選ぶ。
- 球種は任意。番号は scoresheet の `lib/constants/breakingBall.ts` と同じ。
- 自動の判定は、答えが引きずられないようページに表示しない。
- 比べた結果は `reports/swing-evaluation.json` に書く。

## キャップの軌道

元の試合動画が要る。学習モデルは使わない。

```bash
uv run --no-sync track-cap --video C1516.MP4 --out analysis-workspace/games/c1516   # 1. 軌道を追い、ページを作る
open analysis-workspace/games/c1516/reports/cap.html                         # 2. 球ごとに正誤を選び、CSV を書き出す
mv ~/Downloads/cap-truth-c1516.csv \
  analysis-workspace/games/c1516/reports/cap-truth.csv                       # 3. CSV を置く
uv run --no-sync track-cap --out analysis-workspace/games/c1516 --evaluate          # 4. 正誤を数える
```

- 軌道は `pitches/pitch-NNNN/cap.json` に書く。座標は画面上の位置（px）で、実際の距離や球速ではない。
- `score` と `runner_up`（2番目の候補の点）が近い球は、誤りの可能性が高い。

### ホームベース付近をモデルで求める

アプリでは、解析に続けて軌道も求まり、決まらなかった球は、試合の画面の「軌道を直す」で読める。以下はコマンドで行う方法。

位置の読み取りは、まずモデル（YOLOX）に任せ、決まらない球だけを人か AI が読む。`config.json` に `marks` が要る。モデルの作り方は [cap-detector.md](cap-detector.md)。

```bash
track-cap --video C1516.MP4 --out analysis-workspace/games/c1516 --detector models/cap.onnx --device cuda  # 1. モデルで求める
cap-sheet --video C1516.MP4 --out analysis-workspace/games/c1516 --missing                                 # 2. 決まらない球だけ画像にする
```

- モデルの位置は `reports/cap-auto.csv` に書く。実行するたびに作り直すので、手で直さない。
- 決まらなかった球は最後に一覧で出る。画像を読んだら `reports/cap-points.csv` に書く。読まなければ、その球のコースは空のままになる。
- コースの集計と分析画面は、球ごとに `cap-points.csv` を優先し、無ければ `cap-auto.csv` を使う。
- モデルは床に着いたかどうかを見分けない。床に着いた球は `cap-points.csv` に `bounced` を付けて書く。
- `marks` があれば、アプリで読むための拡大画像を `reports/cap-frames/` に切り出す（15球で約6MB）。リリースを直した球は、もう一度実行するとコマがそろう。
- アプリでモデルの球を直すと、その球はモデルの位置を引き継いだ「人が読んだ球」になる。`cap-dataset` は人が読んだ球を学習の正解にするので、違うコマは残さず直す。
- `cap.json` と `cap.html` も作り直す。前に付けた `cap-truth.csv` の正誤は、作り直す前の軌道に対するもの。

### 捕球のコマと平均球速

`track-cap --detector` とアプリの解析は、捕手がキャップを捕ったコマも求めて `reports/catch.json` に書く。捕手の姿勢も推定するので、1球あたり GPU で約1秒、CPU で約9秒長くかかる。`dashboard` を実行すると、リリースからの平均球速が `cap.sqlite` に入る。

- `speed_kmh` はスピードガンの初速、`mean_kmh` は映像から求めた平均。**別の数値なので、混ぜて平均したり比べたりしない。**
- 捕球が見えていた20球で確かめたところ、14球で答えが出て、12球が±1コマ以内だった。30fps では1コマのずれが約3km/h になる。
- 平均球速は「投捕間 ÷ リリースから捕球までの秒数」。リリースから捕球までの距離を、投捕間（標準は 9.22m、`marks` の `distance_m`）と同じとみなす。踏み出しや捕手の位置は計算に入れないので、実際の距離と違う分だけ偏る。スピードガンの値とは、まだ照らし合わせていない。
- 決まらない球は空のままにする。試合の画面の「ここで捕球」「捕球なし」か、`catch-fixes.csv` で直す。直した内容は、解析し直しても残る。
- ファウル、打球、死球、捕球の前に床に着いた球には出さない。床に着いたかどうかは、人が `cap-points.csv` に書いた球だけで分かる。

規則と、確かめた結果は [設計書](superpowers/specs/2026-12-26-catch-speed-design.md) にある。

## コースとフォームの関係

ホームベース付近でのキャップの位置（コース）と、フォームの数値の関係を、投手ごと、同じ球種の中で調べる。元の試合動画が要る。

1. `config.json` に、投手板とホームベースの前の辺の両端を、左から右の順に画面に対する比率で書く。固定カメラなら試合ごとに1回でよい。投手板は、軸足が触れているテープの辺を読む。

   ```json
   "marks": {
     "rubber": [[0.2526, 0.9315], [0.413, 0.962]],
     "plate": [[0.6219, 0.5028], [0.6656, 0.5046]]
   }
   ```

   投手板からベースまでは 9.22m とみなす。会場で違えば `marks` に `distance_m` を書く。

2. 読み取り用の画像を作る。1球につき1枚で、リリースの7〜18コマ後を並べる。右下の赤い数字がフレーム番号、黄色い目盛りが元の動画での位置（px）。

   ```bash
   uv run --no-sync cap-sheet --video C1516.MP4 --out analysis-workspace/games/c1516
   ```

3. `reports/cap-sheets/*.png` からキャップの中心を読み、`reports/cap-points.csv` に書く。人が読んでも、Claude Code に読ませてもよい。

   ```csv
   pitch_id,frame_index,x,y
   pitch-0084,20018,1257,423
   pitch-0084,20020,1248,436
   ```

   - リリースの11〜17コマ後を含めて、1球につき4コマ以上読む。間は4コマまで直線で補う。
   - 白い服やシャツの文字に重なるコマは、拡大して前後の動きとのつながりで確かめる。
   - 見えないコマは書かない。打たれた後や捕られた後の位置も書かない。
   - 床に着いた後のコマには、任意の列 `bounced` に 1 を書く。ベースに届く前（リリースの0.5秒後まで）に床に着いた球は、コースが決まらないので図と関係から除く。
   - 球種や結果、フォームの数値を見ずに読む。見てから読むと、位置の読みが引きずられる。

4. 集計する。`reports/course.html`（ページ）、`course.csv`（1球1行）、`course.json`（関係の一覧）ができる。

   ```bash
   uv run --no-sync course-report --out analysis-workspace/games/c1516
   ```

5. 複数の試合を合わせる。`cap-points.csv` がある全試合を読み、`analysis-workspace/course/` に同じ3つのファイルを作る。

   ```bash
   uv run --no-sync course-report --workspace analysis-workspace
   ```

   - `config.json` の `pitchers` の `person` が同じ投手を1人にまとめる。書かなければ、試合ごとに別の投手になる。
   - カメラの位置や床の印の読み方は試合で違うので、比べるのは同じ試合の球どうしに限る。試合の間の差は関係に数えない。

- コースは、投手板とベースの見え方からカメラの位置を求め、ベースの上の面での位置（m）に直したもの。投手側から見て右がプラス、高さは床から。
- リリースの0.5秒後の位置をコースとする。球速が大きく違う場合は、`marks` に `arrival_sec` を書いて変える。
- 1台のカメラでは奥行きが分からない。0.5秒後にベースの上にいるとみなすので、球速の差はコースの誤差になる。
- ゾーンの内外（`in_zone`）は参考値。打者の肩、腰、膝の高さから求めるので、審判の判定とは一致しないことがある。
- 体の傾き、肩の傾き、腕の高さ、腰の位置は、投げる手が前へ出る動きの8割まで進んだ瞬間に測る。リリースの検出が1コマずれるとこの瞬間もずれるので、変化が球ごとのばらつきより大きい数値には「測り方の誤差のほうが大きい」と出す。その数値の関係は使わない。
- 結果を「打者なし」にした球（投球練習）は集計しない。
- 関係は球種ごとに調べる。8球に満たない球種は調べない。「打者の左右をそろえた相関」は、右打者と左打者の投げ分けだけで出た関係を見分けるためにある。
- 「偶然でも出る確率（全部の組）」は、その球種で全部の数値と左右、高さを同時に見たことを織り込んである。0.05 未満を、関係があるとみなす。
