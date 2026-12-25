#!/usr/bin/env bash
# macOS と Linux で環境を作る（CPU で動かす）。足りないものだけを入れるので、更新を取り込んだ後も同じコマンドでよい。
#   bash scripts/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."

missing=()
for tool in ffmpeg uv node; do
  command -v "$tool" >/dev/null || missing+=("$tool")
done
if [ ${#missing[@]} -gt 0 ]; then
  if ! command -v brew >/dev/null; then
    echo "先に入れてください: ${missing[*]}（macOS なら Homebrew を入れておくと、自動で入ります）" >&2
    exit 1
  fi
  brew install "${missing[@]}"
fi
if ! node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit(a > 22 || (a === 22 && b >= 12) ? 0 : 1)'; then
  echo "アプリには Node 22.12 以上が要ります（今は $(node -v)）。更新してから、もう一度実行してください" >&2
  exit 1
fi
command -v yarn >/dev/null || npm install --global yarn@1
if [[ "$(yarn --version)" != 1.* ]]; then
  echo "Yarn 1 (Classic) が要ります。PATH を確認してから、もう一度実行してください" >&2
  exit 1
fi

[ -x .venv/bin/python ] || uv venv -p 3.12
uv pip install --python .venv -e '.[cpu,dev]'
yarn --cwd app install --frozen-lockfile
uv run --no-sync check-env
uv run --no-sync fetch-cap-model || echo "キャップ検出モデルは後で取得できます: uv run --no-sync fetch-cap-model" >&2
echo "終わりました。yarn --cwd app start でアプリを開けます"
