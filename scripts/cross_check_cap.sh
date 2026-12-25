#!/usr/bin/env bash
# 体育館を1つずつ抜いて学習し、抜いた体育館で採点する。使い方: scripts/cross_check_cap.sh <出力先> <motion|rgb> [train_cap.py の引数]
# DSC_1600 と TINY 戦は同じ体育館なので、まとめて抜く。
set -euo pipefail
out=$1; input=$2; shift 2
export PYTHONUTF8=1
uv run --no-project --python .venv-train python scripts/train_cap.py --input "$input" --out "$out/$input-gym1" --hold c1516 "$@"
uv run --no-project --python .venv-train python scripts/train_cap.py --input "$input" --out "$out/$input-gym2" --hold img "$@"
uv run --no-project --python .venv-train python scripts/train_cap.py --input "$input" --out "$out/$input-gym3" --hold dsc tiny "$@"
