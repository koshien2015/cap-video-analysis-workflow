# 環境の準備

要るものは、FFmpeg（`ffmpeg` と `ffprobe`）、uv、Python 3.11 か 3.12、Node 22.12 以上、yarn 1。準備が済めば、コマンドはどの OS でも同じ（`uv run --no-sync <コマンド>`）。`--no-sync` は、uv に部品を入れ直させないために付ける。

### macOS と Linux（CPU で動かす）

リポジトリのルートで実行する。

```bash
bash scripts/setup.sh
```

Python の仮想環境とアプリの部品を入れ、最後に推論できるかを確かめる。足りないものだけを入れるので、更新を取り込んだ後も同じコマンドを実行する。FFmpeg、uv、Node が無ければ、macOS では [Homebrew](https://brew.sh/ja/) で入れる。Linux では先に入れておく。

Linux（Ubuntu 22.04）では、準備、テスト、アプリでの登録と解析まで確かめた。macOS の実機ではまだ確かめていない。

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

- 環境だけを確かめ直すときは `uv run --no-sync check-env --device cuda:0` を実行する。
- パッケージを手で入れ直すと、rtmlib が CPU 版の `onnxruntime` を連れてきて GPU 版を壊すことがある。そのときは、上のスクリプトをもう一度実行する。
- ONNX Runtime GPU は 1.26 系を使う。1.27 以降の PyPI の配布物は CUDA 13 向けに変わっている（[対応表](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html#requirements)）。

姿勢推定の重みは、初回の実行で `~/.cache/rtmlib/hub/checkpoints/` に取得される。

## キャップ検出モデル

上のスクリプトは、最後にキャップ検出モデル（約36MB）を取得し、SHA-256 を照合して `models/cap.onnx` に置く。取得できなくても準備は終わる。後から取得するときは、次を実行する。

```bash
uv run --no-sync fetch-cap-model
```

- 配布するモデルの版、URL、SHA-256 は `src/cap_game_analysis/cap_model.json` にある。置き場所は、このリポジトリの [GitHub Releases](https://github.com/koshien2015/cap-video-analysis-workflow/releases)。
- 期限付きの URL を受け取ったときは `--url` で渡す。照合は同じ。
- 新しい版が出たら、前の配布版は置き換える。自分で学習したモデルは残す。配布版に替えるときは `--force` を付ける。
