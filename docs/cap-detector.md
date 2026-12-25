# キャップ検出モデル（YOLOX）

固定カメラの映像で、ホームベース周辺を飛ぶキャップの位置を検出する。Ultralytics（AGPL）のコード、重み、ラベルは使わない。
`track-cap --detector` で使う。使い方は [analysis.md](analysis.md) の「ホームベース付近をモデルで求める」。

## 仕組み

1. ベースの周りを正方形に切り出し、896x896px に拡大する。キャップは 1920x1080 でも 5〜10px しかない。切り出す広さは、拡大後のベースの幅が 150px になるように `marks.plate` から決める（`cap_dataset.region_of`）。遠くから撮った映像ほど狭く切り出すので、キャップの大きさがどの試合でもそろう。
2. 今のコマの明るさと、前後それぞれのコマとの差の3枚を YOLOX-s に入れる。止まった物は差が 0 になる。前後の間隔は、fps によらず約 1/30 秒。
3. コマごとに最も確かな候補を1つ残し、`cap_path.fit_path` が時間の2次式に乗るものだけを選ぶ。信頼度の高さは体育館で変わるので、信頼度だけでは切らない。

## 準備（学習する PC だけ）

学習のプログラムと環境は `training/` にまとめ、解析の環境とは分けている。版は `training/uv.lock` で固定し、初めて `uv run --project training` を実行したときに `training/.venv` に入る。学習には NVIDIA GPU が要る。学習中のメモリは約3GB。書き出しだけなら GPU は要らない。

```bash
git clone https://github.com/Megvii-BaseDetection/YOLOX.git models/yolox-src
git -C models/yolox-src checkout 6ddff48
curl -L -o models/yolox_s.pth https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.pth
uv sync --project training
uv run --project training pytest training   # 準備できたかを確かめる
```

証明書のエラーが出たら、`uv sync` に `--system-certs` を付ける。

## 素材を足して学習し直す手順

1. `analyze-game` と `cap-sheet` を実行し、`reports/cap-points.csv` に位置を書く（[analysis.md](analysis.md) の「コースとフォームの関係」）。Claude Code に読ませてよい。モデルの検出結果は見ずに読む。
2. 学習データを作る。新しい試合は `training/gyms.json` に、どの体育館かを書き足す。

   ```bash
   uv run --no-sync cap-dataset --video C1516.MP4 --out analysis-workspace/games/c1516 --dataset analysis-workspace/cap-dataset
   ```

3. 体育館を1つずつ抜いて学習し、抜いた体育館で採点する。

   ```bash
   uv run --project training python training/cross_check.py --out analysis-workspace/cap-detector/試した名前 --stretch
   ```

4. 構成が決まったら全試合で学習し、最後まで使わなかった試合で採点する。

   ```bash
   uv run --project training python training/train_cap.py --stretch --out analysis-workspace/cap-detector/0.3.0
   uv run --project training python training/score_cap.py --model analysis-workspace/cap-detector/0.3.0/cap.pth --data analysis-workspace/cap-dataset-holdout/*.npz
   ```

5. `track-cap` で使う形（ONNX）に書き出す。書き出す前と同じ答えになるかも確かめる。本番に使うと決めるまで、`models/cap.onnx` は上書きしない。

   ```bash
   uv run --project training python training/export_cap.py --model analysis-workspace/cap-detector/0.3.0/cap.pth --out analysis-workspace/cap-detector/0.3.0/cap.onnx
   ```

6. 本番と同じ条件で採点する。`--model` に複数渡すと、動画を1回読むだけで比べられる。

   ```bash
   uv run --no-sync python training/score_track.py --video C1516.MP4 --out analysis-workspace/games/c1516 --model 候補A/cap.onnx 候補B/cap.onnx --save 結果のフォルダ
   ```

**同じ体育館の試合を、学習と採点に分けない。** `cross_check.py` は `gyms.json` を見て体育館ごとにまとめて抜き、書かれていない試合があれば止まる。

### 続きから学習する

上の手順は、手元の素材すべてを使って YOLOX 公式の重みから学習し直す。時間はかかるが、今のモデルはこの方法で作ったので、**普段はこちらを使う**。
前の素材が手元に無いときや、少しだけ足すときは、`--base` で今のモデルの続きから学習できる。

```bash
uv run --project training python training/train_cap.py --base 今のモデルの cap.pth --dataset 新しい素材のフォルダ --stretch --epochs 4 --out analysis-workspace/cap-detector/0.3.0
```

- 学習率の最大は 0.002（公式の重みから始めるときは 0.01）。`--lr` で変えられる。
- 新しい素材だけで続けると、前の体育館で弱くなることがある。残っている素材は一緒に入れ、前の体育館でも採点する。
- 元のモデルが学習に使った試合は `cap.pth` に引き継ぎ、その試合での採点は断る。
- 1回だけ試した。IMG の2試合を見ていないモデルを、DSC_1600（元のモデルも学習済み）だけで2周続けると、IMG の182コマの正解は 160 から 155、誤った位置は 5 から 9 になった（信頼度 0.5 以上）。新しい体育館を足した場合や、公式の重みから学習し直した場合との比較はしていない。

## 配布する

配るのは `cap.onnx` だけ。学習と評価に使う `cap.pth` は別に保管する。学習データは、元の動画と `inputs.sqlite` があれば作り直せる。`cap.pth` には学習に使った試合の名前が入っている。

1. このリポジトリの GitHub Releases に、タグ `cap-yolox-0.3.0` で新しい Release を作り、版を付けた名前（`cap-0.3.0.onnx`）で添付する。前の版は残す。YOLOX の LICENSE（Apache-2.0）も添付し、説明には SHA-256、入力の大きさ、YOLOX-s を元に追加学習したこと、ライセンスを書く。試合名は書かない。
2. 配布情報を書き換える。URL から実際に取得し、手元と同じ中身のときだけ書く。

   ```bash
   uv run --no-sync python training/release_cap.py --model analysis-workspace/cap-detector/0.3.0/cap.onnx --version 0.3.0 --url https://github.com/koshien2015/cap-video-analysis-workflow/releases/download/cap-yolox-0.3.0/cap-0.3.0.onnx
   ```

3. `cap_model.json` の変更をコミットする。取り込んだ人が準備のスクリプトか `fetch-cap-model` を実行すると、新しい版に替わる。

## 結果（2026-12-25）

### 今のモデル（倍率を試合ごとに合わせる）

捕球後なども含むリリース後の全コマで動かした結果。体育館を学習に使っていないモデルで採点した。
コースは、リリースの0.5秒後の位置が、読み取った位置から 6px 以内なら正しいとする。

| 倍率 | 学習 | 6試合のコース（122球） | 間違い | DSC_1600（20球） |
|---|---|---|---|---|
| 一律2倍 | 一律2倍 | 93 | 2 | 10 |
| ベースの幅に合わせる | 一律2倍 | 97 | 4 | 13 |
| ベースの幅に合わせる | 倍率も合わせて再学習（種0） | 105 | 6 | 16 |
| ベースの幅に合わせる | 倍率も合わせて再学習（種1） | 100 | 6 | 17 |

- 倍率を合わせて改善したのは、遠くから撮った DSC_1600。ほかの試合の数球の差は、学習の乱数の種を変えただけでも出る。C1516 は種によって 23球と18球に分かれた。
- 出せる球が増えた分、間違いも 2球から 6球に増えた。どれも同じ基準（検出できたコマが7割以上）で選んでいる。
- 150px という値は、この6試合と東大A 戦の結果を見て決めた。

`models/cap.onnx` は6試合すべてで学習したもの（種0）。学習に使っていない東大A 戦（18球、143コマ）で、同じ倍率の合わせ方で比べた:

| モデル | 軌道が決まった球 | 6px 以内 | 6px 超 | コースが正しい（10球） |
|---|---|---|---|---|
| 前のモデル | 16 | 123コマ | 1 | 9 |
| 今のモデル | 17 | 131コマ | 0 | 9 |

東大A 戦はもう何度も比較に使った。次に構成を変えるときは、別の試合を最後の採点に取っておく。

### 前のモデル（一律2倍）

構成を選んだときの記録。

正解は Claude（Opus 5.6）の読み取り。読み取り点から 6px 以内を正解とする。

体育館を1つずつ抜いた採点（6試合、124球、1,356コマ）:

| 構成 | 1位の候補が正しい | 軌道で選んだ後の正解 | 軌道で選んだ後の誤り |
|---|---|---|---|
| 3コマの明るさ、s | 80.2% | 75.5% | 20 |
| 3コマの明るさ、m | 79.8% | 76.9% | 54 |
| 前後との差、s | 82.1% | 81.3% | 40 |
| 前後との差＋引き伸ばし、s（採用） | 84.1% | 81.6% | 22 |

- どの構成も学習は体育館ごとに1回だけ。数ポイントの差は偶然でも出る。m は1回学習に失敗し（損失が下がらない）、乱数の種を変えてやり直した。m と差の入力の組み合わせは試していない。
- 同じ1試合（C1516）で比べると、`track-cap` 0.2 は正解 53%・誤り34コマ、採用した構成は 69%・誤り7コマ。
- 構成も後処理もこの採点を見て選んだので、表の数字は少し甘い。

選ぶのに使わなかった試合（東大A 対 世田谷Northen 2回裏、18球、143コマ、60fps。C1516 と同じ体育館で別の視点）:

| 学習に使った試合 | 1位の候補が正しい | 軌道で選んだ後の正解 | 誤り |
|---|---|---|---|
| 6試合すべて | 136（95%） | 119（83%） | 0 |
| この体育館を除く5試合 | 136（95%） | 120（84%） | 0 |

#### 本番と同じ条件

上の2つの表は、キャップが見えるコマだけで、軌道の基準（実際に検出できたコマの割合）を4割にして採点したもの。
今の基準は7割。次の表は、全コマで動かした結果。
コースは、リリースの0.5秒後の位置が、読み取った位置から 6px 以内なら正しいとする。

| 試合 | コースが正しい | 間違い | 出せない |
|---|---|---|---|
| 6試合（122球） | 93（76%） | 2 | 27 |
| 東大A 戦（10球） | 9 | 1 | 0 |

- 間違いは、6試合の2球が 6.7px と 8.2px、東大A 戦の1球が 7.8px のずれ。基準が4割のときは、6試合で正しい97球、間違い9球だった。
- 7割という基準は、この6試合を見て決めた。東大A 戦の結果は基準を変えても同じ。
- 全試合で学習したモデルを `track-cap` で東大A 戦に使うと、18球中16球で軌道が決まり、読み取った位置から 6px を超えたコマは 130 コマ中 0。
- 体育館による差が大きい。TINY 戦は55球中49球、DSC_1600 は20球中10球でコースが正しい。

## 分かっている限界

- 画面上でほとんど動かない球は、止まった物とみなして出さない。
- リリース直後のキャップは範囲の外にある。`track-cap` は、そこだけ以前からの差分の方法で追う。
- 床に着いたかどうかは見分けない。
- 正解の読み取りは、人が全コマを確かめたものではない。
- 白っぽいキャップ、固定カメラ、1920x1080 で、`marks.plate` がある試合だけが対象。ベースが 91px より大きく写る映像は、学習データにできない（検出はできる）。
- YOLOX のコードは Apache-2.0。公開されている重みの学習データ（COCO）の利用条件は確認していない。外部提供の前に確認する。
