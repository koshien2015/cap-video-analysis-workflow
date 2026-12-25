# キャップ検出モデル（YOLOX）

固定カメラの映像で、ホームベース周辺を飛ぶキャップの位置を検出する。Ultralytics（AGPL）のコード、重み、ラベルは使わない。
まだ `track-cap` や `course-report` にはつないでいない。

## 仕組み

1. ベースを中心に 448x448px を原寸で切り出し、2倍に拡大する。キャップは 1920x1080 でも 5〜10px しかない。
2. 今のコマの明るさと、前後それぞれのコマとの差の3枚を YOLOX-s に入れる。止まった物は差が 0 になる。前後の間隔は、fps によらず約 1/30 秒。
3. コマごとに最も確かな候補を1つ残し、`cap_path.fit_path` が時間の2次式に乗るものだけを選ぶ。信頼度の高さは体育館で変わるので、信頼度だけでは切らない。

## 準備（学習する PC だけ）

推論の環境（`.venv`）とは分ける。`models/` と `.venv-train/` は `.gitignore` 対象。

```bash
uv venv --python 3.12 .venv-train
uv pip install --python .venv-train/Scripts/python.exe torch torchvision --index-url https://download.pytorch.org/whl/cu126
uv pip install --python .venv-train/Scripts/python.exe numpy opencv-python-headless loguru pytest
git clone https://github.com/Megvii-BaseDetection/YOLOX.git models/yolox-src   # 6ddff48 で確認
curl -L -o models/yolox_s.pth https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.pth
```

証明書のエラーが出たら、`uv pip install` に `--system-certs` を付ける。

## 素材を増やす手順

1. `analyze-game` と `cap-sheet` を実行し、`reports/cap-points.csv` に位置を書く（[analysis.md](analysis.md) の「コースとフォームの関係」）。Claude Code に読ませてよい。モデルの検出結果は見ずに読む。
2. 学習データを作る。

   ```bash
   cap-dataset --video C1516.MP4 --out analysis-workspace/games/c1516 --dataset analysis-workspace/cap-dataset
   ```

3. 体育館を1つずつ抜いて学習し、抜いた体育館で採点する。

   ```bash
   scripts/cross_check_cap.sh analysis-workspace/cap-detector/試した名前 diff --stretch
   ```

4. 構成が決まったら全試合で学習し、最後まで使わなかった試合で採点する。

   ```bash
   .venv-train/Scripts/python scripts/train_cap.py --stretch --out analysis-workspace/cap-detector/final
   .venv-train/Scripts/python scripts/score_cap.py --model analysis-workspace/cap-detector/final/cap.pth --data analysis-workspace/cap-dataset-holdout/*.npz
   ```

**同じ体育館の試合を、学習と採点に分けない。** DSC_1600 と TINY 戦は同じ体育館なので、`cross_check_cap.sh` はまとめて抜く。体育館が増えたら、このスクリプトに足す。

## 結果（2026-12-25）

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

## 分かっている限界

- 見逃しの大半は後処理による。4球は軌道が1つも出なかった。3球は読み取ったコマが4つしかなく、軌道に要る5点に届かない。1球は画面上でほとんど動かず、止まった物とみなした。
- キャップが見えると分かっているコマだけで軌道を採点している。捕球後や打たれた後のコマが混ざる実際の使い方では、まだ測っていない。
- リリース直後のキャップは範囲の外にあり、検出できない。
- 正解の読み取りは、人が全コマを確かめたものではない。
- 白っぽいキャップ、固定カメラ、1920x1080 で、`marks.plate` がある試合だけが対象。
- YOLOX のコードは Apache-2.0。公開されている重みの学習データ（COCO）の利用条件は確認していない。外部提供の前に確認する。
