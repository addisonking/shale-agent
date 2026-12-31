#!/bin/sh
# some tasks, several times over: evals/repeat.sh <model> [times] [names]. the ones that send, unless told otherwise
cd "$(dirname "$0")/.."
mkdir -p runs
for n in $(seq "${2:-4}"); do RUN=$n uv run python evals/sim.py "$1" -k "${3:-send}" > "runs/repeat-$1-$n.txt" 2>&1 & done
wait
cat runs/repeat-$1-*.txt | grep -E "PASS|FAIL|Error" | sort -k3
