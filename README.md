# cap-game-analysis

キャップ野球の試合動画から投球を自動で切り出し、フォーム、コース、軌道、結果を投手ごとに見比べるためのツール。
すべて手元の PC で動く。動画や骨格を外部へ送ることはない。

## できること

| 見たいこと | 出てくるもの | 使うコマンド |
|---|---|---|
| 全試合の進み具合と分析 | ブラウザの画面 | `start-app.cmd` |
| 投球の場面だけを見る | 1球ごとの動画と3コマの画像 | `analyze-game` |
| 全試合を通した投手の傾向 | コース、球種ごとの結果、軌道、フォームとボールの関係 | `dashboard` |
| 球種によるフォームの違い | リリースをそろえた映像と骨格の比較 | `form-view` |
| 投手1人のまとめ | 球種の差が出る時点、ばらつき、投げるうちの変化 | `pitcher-report` |
| 打席とカウント | 打者ごとの打席の一覧。スコアブックがあれば打者名も | `at-bats` |
| キャップの軌道 | 手元からベース付近までの軌道（画面上の位置） | `track-cap` |
| コースとフォームの関係 | ベース上での位置と、フォームの数値との相関 | `course-report` |

コースと軌道はカメラ1台からの推定で、回転数と曲がりの大きさは出さない。球速は、スピードガンの値を入力した球だけに出す。打席とカウントは、アプリの1試合の画面に出る。

## 向いている映像

- **固定カメラで、投手の後ろから**撮ったもの。投手と打者の全身が入っていること。
- 1920x1080、30fps 以上。フォームの細かい比較には 60fps が向く。
- キャップは白っぽいもの。軌道とコースを見るには、投手板とホームベースも写っていること。

## 全体の流れ

```mermaid
flowchart TD
  V[試合動画] --> A["analyze-game<br>投球の切り出し、骨格、リリース"]
  C["config.json<br>範囲、投手、投手板とベースの位置"] --> A
  A --> L["アプリ<br>結果、球種、球速を入力"]
  A --> T["track-cap<br>キャップの軌道"]
  T -->|決まらない球だけ| S["cap-sheet<br>画像から人か AI が読む"]
  L --> D["dashboard<br>全試合の分析画面"]
  T --> D
  S --> D
```

`analyze-game` までで、投球の一覧とフォームは見られる。結果の入力とキャップの軌道は、必要になったときに足せばよい。

## はじめに

Windows と NVIDIA GPU の場合。macOS や GPU の無い PC は[環境の準備](docs/setup.md)を参照。

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup-windows.ps1
```

キャップの軌道をモデルで求めるには、`models/cap.onnx` も要る。重みはリポジトリに入れていないので、持っている PC からコピーするか、[学習して作る](docs/cap-detector.md)。

## アプリを開く

`start-app.cmd` をダブルクリックすると、ブラウザに画面が開く。終わるときは、一緒に開いた黒い窓を閉じる。

- **試合**: 全試合の進み具合と、次にすること。名前を押すと、その試合の分析を開く
  - **1試合**: 全投球のコース、球種ごとの姿勢と結果、打席ごとの配球、カウント別の球種
  - **1打席**: 打席の一覧で打者を押すと開く。投げた順のコースと軌道、カウント、その打席の姿勢の重ね合わせ
  - **1球**: 図の点か、打席の一覧の球を押すと開く。軌道、骨格と映像、フォームの数値
- **投球の確認と入力**: 投球かどうか、結果、球種、スピードガンの球速、リリースの直し、メモ。選ぶたびに保存する。試合の一覧の「投球の確認」の数か、1球の画面の「入力を直す」から開く
- **全試合の傾向**: 投手くらべ、フォームとボールの関係、安定度

入力や設定が変わっていれば、分析を開いたときに作り直す。終わるまでは前の結果を「古い」と示して出す。

動画の登録、解析、キャップの読み取りはまだアプリではできない。次の手順で、コマンドで行う。アプリはこの PC の中だけで動き、ほかの PC からは開けない。

## 1試合を分析する

以下はすべて、リポジトリのルートで、同じ PowerShell から実行する。

### 1. 設定を書く

動画の名前と試合の ID を決め、作業フォルダに `config.json` を置く。同じ会場、同じカメラ位置の試合があれば、その `config.json` をコピーする。無ければ[設定の例](docs/game.md#設定の例)から始める。

```powershell
$video = '.\C1517.MP4'
$game = 'c1517'
$work = ".\analysis-workspace\games\$game"
New-Item -ItemType Directory -Force $work | Out-Null
```

| 項目 | 何に使うか | 要る場面 |
|---|---|---|
| `roles`、`activity_roi` | 投手と打者が立つ範囲 | 必ず |
| `pitchers` | 投手の名前と、投げ始めの区間 | `dashboard`、`pitcher-report` |
| `marks` | 投手板とホームベースの位置 | 軌道をモデルで求めるとき、コース |

`pitchers` は投球の一覧を見てから書けばよい（手順3）。書き方は [`pitchers`](docs/analysis.md#分析画面dashboard) と [`marks`](docs/analysis.md#コースとフォームの関係) を参照。

### 2. 範囲を確かめてから解析する

```powershell
$options = @('--video', $video, '--game-id', $game, '--out', $work, '--config', "$work\config.json", '--device', 'cuda:0')
.\.venv\Scripts\analyze-game.exe @options --preview
Invoke-Item "$work\reports\roi-preview.jpg"
```

投手と打者の足元が、それぞれの枠に入っているかを見る。外れていれば[範囲を直す](docs/game.md#範囲roiの決め方)。よければ解析する。

```powershell
.\.venv\Scripts\analyze-game.exe @options
Invoke-Item "$work\reports\index.html"
```

途中で止めても、同じコマンドで続きから動く。投球かどうかの判定の誤りは、次の手順の画面で直す。

### 3. 投手と結果を入力する

`config.json` に `pitchers` を書き足す。続けて[アプリ](#アプリを開く)で試合の「投球の確認」の数を押し、1球ずつ選ぶ。

- 結果は `1`〜`9`、投球ではない区間は `0`、次の球は `N`、前の球は `P`、もう一度再生は `R`、1コマずつは `←` `→`。
- 投球練習は「打者なし」にする。球種と球速は、分かる球だけでよい。
- 「保存しました」と出れば残っている。CSV を書き出して置き直す必要はない。

続けて、スコアブック（cap-scorebook.com）の記録があれば、打者名と打席を付けられる。

```powershell
.\.venv\Scripts\scorebook-link.exe --out $work --game <スコアブックの試合の URL> --half bottom --inning 1
.\.venv\Scripts\at-bats.exe --out $work
```

`--half` は映像に写っている攻撃（表は `top`、裏は `bottom`）。[見方と限界](docs/analysis.md#打席とカウントat-bats)

### 4. キャップの軌道を求める（任意）

`config.json` に `marks` を書いてから実行する。

```powershell
.\.venv\Scripts\track-cap.exe --video $video --out $work --detector .\models\cap.onnx --device cuda
.\.venv\Scripts\cap-sheet.exe --video $video --out $work --missing
```

1行目がモデルで軌道を求め、決まらなかった球を最後に知らせる。2行目はその球だけを画像にする。画像を読んで `cap-points.csv` に書けばコースが埋まり、書かなければ空のまま残る（[読み方](docs/analysis.md#コースとフォームの関係)）。

### 5. 分析画面を開く

[アプリ](#アプリを開く)で試合の名前を押す。アプリの無い人に渡すときは、ファイル1つで開ける HTML を作る。

```powershell
.\.venv\Scripts\dashboard.exe
Invoke-Item .\analysis-workspace\dashboard\index.html
```

`pitchers` を書いた全試合が1つの画面に出る。入力や設定を直したら、もう一度実行する。

## ファイルの置き場所

```
analysis-workspace/            動画から作ったもの。リポジトリには入らない
├─ games/<試合の ID>/
│  ├─ config.json              人が書く設定
│  ├─ pitches/pitch-NNNN/      1球ごとの骨格、動画、軌道
│  └─ reports/                 確認や入力のページと、人が入力した CSV
├─ dashboard/index.html        全試合の分析画面
├─ inputs.sqlite               人が入力したものの原本
└─ cap.sqlite                  集計用。毎回作り直す
app/                           ブラウザの画面と、その API
models/                        キャップ検出モデル。リポジトリには入らない
```

**消すと戻せないのは、`inputs.sqlite`、各試合の `config.json`、`reports/` の `*-truth.csv` と `truth.csv`。** ほかは動画があれば作り直せる。入力の控えは `.\.venv\Scripts\inputs.exe --export 控えのフォルダ` で CSV に書き出せる。

分析画面の HTML には選手の名前、骨格、結果が入る。ファイルを渡す相手に注意する。

## 困ったとき

| 症状 | 見る所 |
|---|---|
| 投球が抜ける、投手や打者を取り違える | [範囲の決め方](docs/game.md#範囲roiの決め方) |
| `.venv\Scripts` に目当てのコマンドが無い | 更新を取り込んだ後に増えたもの。`setup-windows.ps1` をもう一度実行する |
| GPU で動かない | `.\.venv\Scripts\check-env.exe --device cuda:0` と[環境の準備](docs/setup.md) |
| リリースのコマがずれている | [リリースのコマを直す](docs/analysis.md#リリースのコマを直す) |
| アプリに「使われています」と出て終わる | もう開いている。表示された URL をブラウザで開く |
| 分析画面に試合が出ない | その試合の `config.json` に `pitchers` があるか |
| 数値をどこまで信じてよいか | [分かっている限界](docs/development.md#分かっている限界) |

## 詳しい文書

- [環境の準備](docs/setup.md)
- [新しい試合を解析する手順](docs/game.md): 引数、設定の全項目、工程と出力
- [フォーム分析と精度評価](docs/analysis.md): 各ページの見方、入力、軌道、コース、SQLite の表
- [キャップ検出モデル](docs/cap-detector.md): 学習の手順と精度
- [開発方針と検証結果](docs/development.md): 方針、限界、テスト
