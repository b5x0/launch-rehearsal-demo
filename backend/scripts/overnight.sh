#!/bin/sh
# Overnight batch, run inside the container from /app/backend. Sequential so cost tags stay clean.
# Stops if the cumulative spend in the usage log passes STOP_USD (the proxy also hard-stops at its cap).
cd /app/backend
STOP_USD=${STOP_USD:-12}
spent() { python3 -c "import json;print(round(sum(json.loads(l)['cost_usd'] for l in open('logs/llm_usage.jsonl')),3))"; }
check() { s=$(spent); echo "[$(date -u +%H:%M:%S)] spent so far \$$s"; python3 -c "import sys;sys.exit(0 if $s < $STOP_USD else 1)" || { echo "STOP: spend $s >= $STOP_USD"; exit 3; }; }
mkdir -p runs/sim-a runs/sim-b runs/sim-c runs/sim-c2
check
echo "== backtest, all 14 cases"; uv run --no-sync python scripts/backtest_demo.py; check
echo "== sim A"; uv run --no-sync python scripts/run_full.py --seed runs/sim-a/seed.md --out runs/sim-a --title sim-a --premortem --iterations 2 --candidates 2; check
echo "== sim C"; uv run --no-sync python scripts/run_full.py --seed runs/sim-c/seed.md --out runs/sim-c --title sim-c --premortem --iterations 2 --candidates 2; check
echo "== sim B"; uv run --no-sync python scripts/run_full.py --seed runs/sim-b/seed.md --out runs/sim-b --title sim-b; check
echo "== sim C repeat"; uv run --no-sync python scripts/run_full.py --seed runs/sim-c2/seed.md --out runs/sim-c2 --title sim-c-repeat --premortem --iterations 2 --candidates 2 --repeat-label 2; check
echo "== ALL DONE"
