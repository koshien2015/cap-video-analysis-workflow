# 環境の準備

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
