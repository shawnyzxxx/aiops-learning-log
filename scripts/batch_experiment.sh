#!/usr/bin/env bash
# batch_experiment.sh v2 - d18 assistant verification: 3 faults x 2 rounds
# Anchors on line numbers so only NEW alert lines after injection are counted.
set -u
cd /home/shawny/aiops || exit 1

echo "===== batch experiment start $(date '+%F %T') ====="

run_round() {
  local fault="$1" alert="$2" round="$3"
  echo "--- round $round: $fault (expect $alert) ---"

  local ln0
  ln0=$(wc -l < alerts.log)
  local t0
  t0=$(date '+%T')
  bash faults.sh "$fault"
  echo "inject time: $t0"

  local fired=""
  local i
  for i in $(seq 1 30); do
    fired=$(tail -n +$((ln0+1)) alerts.log | grep "$alert" | grep firing | tail -1 | grep -o '"time": "[^"]*"' | cut -d'"' -f4)
    if [ -n "$fired" ]; then break; fi
    sleep 3
  done
  echo "firing time: ${fired:-NOT-FIRED}"

  if [ -z "$fired" ]; then
    echo "no alert this round, skip assistant call"
    echo ""
    return
  fi

  local ln1
  ln1=$(wc -l < alerts.log)

  .venv/bin/python ops_helper.py analyze --alert "$alert" --save "result_r${round}.json" 2>&1 | head -6
  echo "assistant output saved to result_r${round}.json"

  local resolved=""
  for i in $(seq 1 40); do
    resolved=$(tail -n +$((ln1+1)) alerts.log | grep "$alert" | grep resolved | tail -1 | grep -o '"time": "[^"]*"' | cut -d'"' -f4)
    if [ -n "$resolved" ]; then break; fi
    sleep 3
  done
  echo "resolved time: ${resolved:-NOT-SEEN}"
  echo ""
}

run_round slow  HighLatency   1
run_round error HighErrorRate 2
run_round down  AppDown       3
run_round slow  HighLatency   4
run_round error HighErrorRate 5
run_round down  AppDown       6

echo "===== batch experiment end $(date '+%F %T') ====="
ls -la result_r*.json 2>/dev/null || echo "no result files"
