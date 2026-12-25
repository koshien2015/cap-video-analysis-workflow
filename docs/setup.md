# 環境の準備

このページは、初めてダウンロードした人がアプリを開き、動画を解析できるところまでの手順。すでに環境がある人は [更新・バックアップ](#更新バックアップ) を参照。

## 1. ファイルを取得する

### ZIP で取得（Git 不要）

1. [GitHub のリポジトリ](https://github.com/koshien2015/cap-video-analysis-workflow) を開く。
2. 「Code」→「Download ZIP」で取得する。
3. ZIP をすべて展開する（ZIP の中から直接スクリプトを開かない）。たとえば Windows ならドキュメント内に置く。
4. 展開先から、`README.md`、`scripts`、`app`、`start-app.cmd` が並んでいるフォルダを開く。以下ではここを「リポジトリのルート」と呼ぶ。

### Git で取得（開発者向け）

[Git](https://git-scm.com/downloads) をインストール済みなら、ターミナルで実行する。

```bash
git clone https://github.com/koshien2015/cap-video-analysis-workflow.git
cd cap-video-analysis-workflow
```

初回セットアップ時にはソフトウェアやモデルをダウンロードするので、インターネット接続が必要。動画は元の場所から読み込むため、移動や削除をせず保管する。解析結果は別途 `analysis-workspace/` に作られる。

## 2. OS ごとのセットアップ

### Windows

Windows では FFmpeg、uv、Node.js、Yarn、Visual C++ 再頒布可能パッケージ、Python の仮想環境をスクリプトで準備する。不足しているツールの導入には winget を使う。winget が見つからなければ、Microsoft Store の「アプリ インストーラー」を確認する。

- NVIDIA GPU を使う場合: [NVIDIA ドライバー](https://www.nvidia.com/Download/index.aspx) を先に入れ、`setup-gpu.cmd` をダブルクリックする。CUDA Toolkit と cuDNN は Python の仮想環境に入るので別途導入しなくてよい。
- GPU がない、AMD / Intel GPU を使っている、または CPU で試したい場合: `setup-cpu.cmd` をダブルクリックする。

インストーラーから確認が出た場合は内容を確認して進める。セットアップでエラーが出た場合は画面を閉じず、表示された内容を控える。終了後は新しくターミナルを開くと、更新された PATH を読み込める。

#### PowerShell から実行する場合

エクスプローラーでリポジトリのルートを開き、アドレスバーに `powershell` と入力して Enter を押す。以下のどちらかを実行する。

NVIDIA GPU:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-windows.ps1
```

CPU:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-windows.ps1 -Cpu
```

これらはそれぞれ `setup-gpu.cmd` と `setup-cpu.cmd` が実行するコマンドと同じ。実行ポリシーの指定はこの PowerShell プロセスに限られる。信頼できるリポジトリから取得したスクリプトだけを実行すること。

### macOS と Linux

この手順は CPU 用。Linux（Ubuntu 22.04）では、準備、テスト、アプリでの登録と解析まで確認済み。macOS の実機ではまだ確認していない。Linux の NVIDIA GPU 用セットアップは提供していない。WSL2 はこの手順での動作を確認していない。

#### macOS

ターミナルを開く。[Homebrew](https://brew.sh/ja/) をインストール済みなら、足りない FFmpeg、uv、Node.js はセットアップスクリプトが Homebrew で導入する。Homebrew を使わない場合は下の Linux と同様、先に必要なツールを用意する。

#### Linux（Ubuntu 22.04 の例）

ターミナルを開き、FFmpeg を入れる。Git で取得する場合は Git も入れる。

```bash
sudo apt update
sudo apt install ffmpeg
# Git で取得する場合のみ
sudo apt install git
```

続けて [uv のインストール手順](https://docs.astral.sh/uv/getting-started/installation/) と [Node.js のダウンロードページ](https://nodejs.org/ja/download) に従い、uv と Node.js 22.12 以上（npm を含む）を用意する。Ubuntu 22.04 の標準パッケージだけでは必要な Node.js のバージョンにならない場合があるので確認する。

```bash
ffmpeg -version
ffprobe -version
uv --version
node --version
npm --version
```

#### 共通のセットアップ

ターミナルでリポジトリのルートに移動する。例: ホームフォルダに Git で取得した場合は `cd ~/cap-video-analysis-workflow`。ZIP の場合は実際の展開先を指定する。

```bash
bash scripts/setup.sh
```

Python 3.12 の仮想環境とアプリの部品を入れ、最後に推論できるかを確かめる。Yarn 1 が入っていなければ npm で導入する。

## 3. セットアップの結果を確認する

`check-env` が実行され、Python、FFmpeg、GPU（GPU 版のみ）、実際のモデルによる推論が確認される。

| 表示 | 意味 |
|---|---|
| `[OK] 推論: CUDAExecutionProvider` | NVIDIA GPU で人物検出の推論セッションが使用できた |
| `[OK] 推論: CPUExecutionProvider` | CPU で人物検出の推論セッションが使用できた |
| `[NG] 推論: GPU での推論に失敗し、CPU に切り替わりました…` | GPU の準備ができていない。[NVIDIA GPU が使えないとき](#nvidia-gpu-が使えないとき)を参照 |
| `[NG] ...` | 表示された項目の準備に失敗した |

姿勢推定の重みは、初回の動作確認で `~/.cache/rtmlib/hub/checkpoints/` に取得される。キャップ検出モデルの取得は別の処理で、警告が出た場合は [キャップ検出モデル](#キャップ検出モデル) を参照。

環境だけを確かめ直す場合はセットアップ後、新しいターミナルでルートから次を実行する。

```bash
uv run --no-sync check-env
```

NVIDIA GPU 版ではこちらを実行する。

```bash
uv run --no-sync check-env --device cuda:0
```

`--no-sync` は uv に部品を入れ直させないために付ける。セットアップ後の CLI コマンドでも同様。特に GPU 環境では、自己判断で `uv sync` や CPU 版 ONNX Runtime の追加インストールをしない。

## 4. アプリを起動する

Windows は `start-app.cmd` をダブルクリックする。PowerShell から実行するなら、リポジトリのルートで `yarn.cmd --cwd app start` と書く（`yarn` だけでは、実行ポリシーで止まることがある）。

macOS・Linux では、リポジトリのルートで実行する。

```bash
yarn --cwd app start
```

初回は画面を構築してからブラウザを開く。ブラウザが自動で開かなければターミナルに表示された URL を開く。試合一覧が表示されたら [1試合を分析する](../README.md#1試合を分析する) に進む。短い試合動画で登録・撮影範囲の設定・解析・再生まで確かめるとよい。停止するには起動したターミナルで Ctrl+C を押す。

## 困ったとき

| 症状 | 対処 |
|---|---|
| Windows で winget が見つからない | 「アプリ インストーラー」を確認する |
| ツールを入れたのに見つからない | 古いターミナルを閉じ、新しいターミナルでセットアップを再実行する |
| Node.js が古い | 22.12 以上に更新し、`node --version` を確認する |
| Yarn が 1 系ではない | `yarn --version`（PowerShell では `yarn.cmd --version`）で確認し、Yarn Classic (1.x) が PATH 上で使える状態にする。別のプロジェクトで使っている Yarn は不用意に置き換えない |
| `[NG] FFmpeg` | `ffmpeg -version` と `ffprobe -version` が両方実行できるか確認する |
| モデル取得で失敗する | インターネット接続とエラー内容を確認し、再実行する。キャップ検出モデルだけなら下の再取得手順を使う |
| アプリが起動しない | セットアップが完了したか確認する。Windows では `start-app.cmd` を開き、macOS・Linux ではルートで `yarn --cwd app start` を実行して、エラーを読む |
| セットアップが証明書のエラー（`invalid peer certificate` など）で止まる | ウイルス対策ソフトや社内のネットワークが通信を検査していると起きる。同じターミナルで、OS の証明書を使う設定をしてからセットアップを実行する。PowerShell は `$env:UV_SYSTEM_CERTS = "1"`、macOS・Linux は `export UV_SYSTEM_CERTS=1` |
| 動画がブラウザで再生できない | `check-env` に libx264 が使えない旨の表示がないか確認する |

### NVIDIA GPU が使えないとき

1. 新しい PowerShell で `nvidia-smi` を実行し、GPU とドライバーの情報が表示されるか確認する。
2. `uv run --no-sync check-env --device cuda:0` でエラー全文を確認する。ドライバーが古い場合は更新する。
3. GPU 用セットアップを再実行する。rtmlib が依存する CPU 版 `onnxruntime` と GPU 版は同じ場所にファイルを置くため、両方が混在すると壊れる。スクリプトは両方を外して必要な版を入れ直す。
4. 解消しない場合は CPU 用セットアップで利用できるか確認する。すでに登録した動画は設定ファイルに GPU 指定が残る場合があるため、アプリを閉じて `analysis-workspace/games/<映像の ID>/config.json` の `runtime.device` を `cpu` に直す（GPU へ戻す場合は `cuda:0`）。入力データのバックアップを取ってから編集する。

**GPU の世代が違っても、手順は同じ。** 新しい GPU でも CUDA 13 系は要らない。NVIDIA の資料では、CUDA 12 系と cuDNN 9.10 は GTX 900 番台から RTX 50 番台までに対応し（[対応表](https://docs.nvidia.com/deeplearning/backend/v9.10.2/reference/support-matrix.html)）、CUDA 13 系は GTX 10 番台以前を外している。違うのはドライバーで、RTX 50 番台は 570.65 以上、それより前は 527.41 以上が要る。全部の世代を実機で確かめたわけではないので、最後の `check-env` の表示で確かめる。

GPU 版 ONNX Runtime は 1.26 系に制限しており、CUDA 12 系と cuDNN 9.10 系を仮想環境へ導入する。CUDA 13 系のパッケージや、PyPI の 1.27 以降へ勝手に更新しない（[対応表](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html#requirements)）。

エラーを報告するときは OS、GPU（あれば）、Node.js の版、セットアップで選んだ CPU / GPU、失敗したコマンドとエラー全文を添える。選手の映像、名前、入力データ、個人のパスなどは必要がなければ公開しない。

## キャップ検出モデル

上のスクリプトは、最後にキャップ検出モデル（約36MB）を取得し、SHA-256 を照合して `models/cap.onnx` に置く。取得できなくても準備は終わる。後から取得するときは、次を実行する。

```bash
uv run --no-sync fetch-cap-model
```

- 配布するモデルの版、URL、SHA-256 は `src/cap_game_analysis/cap_model.json` にある。置き場所は、このリポジトリの [GitHub Releases](https://github.com/koshien2015/cap-video-analysis-workflow/releases)。
- 期限付きの URL を受け取ったときは `--url` で渡す。照合は同じ。
- 新しい版が出たら、前の配布版は置き換える。自分で学習したモデルは残す。配布版に替えるときは `--force` を付ける。

## 更新・バックアップ

アプリと解析を停止してから作業する。事前に `analysis-workspace/` を別の場所へコピーして控えを取る。特に `inputs.sqlite`、各映像の `config.json`、`reports/` の `*-truth.csv` と `truth.csv` は失うと再入力が必要。元の動画や自分で学習したモデルも保管する。

Git で取得している場合はリポジトリのルートで実行する。

```bash
git pull --ff-only
```

その後、最初と同じ CPU / GPU 用セットアップを再実行する。ローカル変更などで Git の更新に失敗した場合は、強制リセットせず確認する。

ZIP で取得した場合は、新しい ZIP を別フォルダへ展開してセットアップする。旧フォルダはそのまま残し、停止した状態で控えから `analysis-workspace/` と必要に応じて自分で学習したモデルを新しいフォルダへコピーする。元の動画の場所は変えない。新しい環境で既存の試合と入力結果を確認できるまでは旧フォルダを消さない。

**元の動画を旧フォルダの中に置いていた場合は、旧フォルダを消す前に、動画を新しいフォルダか別の場所へ移す。** 一緒に消すと元に戻せない。移した後は、アプリの「撮影範囲」の画面で同じ動画を選び直す。

Python の依存関係はバージョン範囲から解決されるため、異なる時期のセットアップで完全に同じ版になるとは限らない。

利用をやめる場合は、必要な入力・解析結果・動画を控えたうえで取得したフォルダを削除すればよい。セットアップで導入した FFmpeg、uv、Node.js、Yarn などは他のアプリにも使われるので自動ではアンインストールしない。
