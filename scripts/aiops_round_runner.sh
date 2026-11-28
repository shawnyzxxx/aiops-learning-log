#!/bin/sh
cd $HOME/aiops || { echo "cd failed"; exit 1; }
L=$HOME/aiops/alerts.log
R=$HOME/aiops/aiops_round_runner.log
VENV=$HOME/aiops/.venv/bin/python

log() {
  echo "$*"
  echo "$*" >> "$R"
}

count_level() {
  grep "$1" "$L" 2>/dev/null | grep -c '"level": *"$2"'
}

count_level() {
  grep "$1" "$L" 2>/dev/null | grep -c "\"level\": *\"$2\""
}

wait_new() {
  i=0
  while [ $i -lt 90 ]; do
    c=$(count_level "$1" "$2")
    if [ "$c" -gt "$3" ]; then
      grep "$1" "$L" 2>/dev/null | grep "\"level\": *\"$2\"" | tail -1
      return 0
    fi
    sleep 1
    i=$((i+1))
  done
  return 1
}

echo "===== RUNNER START $(date +%T) ====="
echo "--- alerts.log last line (format check) ---"
tail -1 "$L"

n=0
for f in slow error down slow error down; do
  n=$((n+1))
  case "$f" in
    slow)  A=HighLatency ;;
    error) A=HighErrorRate ;;
    down)  A=AppDown ;;
  esac
  log "==== ROUND $n fault=$f alert=$A ===="
  bf=$(count_level "$A" firing)
  br=$(count_level "$A" resolved)
  log "BASE firing=$bf resolved=$br"
  bash $HOME/aiops/faults.sh "$f" >/dev/null 2>&1
  log "INJECT ts=$(date +%T)"
  if FL=$(wait_new "$A" firing "$bf"); then
    log "FIRING $FL"
    $VENV ops_helper.py analyze --alert "$A" --save "result_r$n.json" > /tmp/ah_r$n.out 2>&1
    log "--- ANALYZE r$n output ---"
    cat /tmp/ah_r$n.out >> "$R"
    ls -la "result_r$n.json" >> "$R" 2>&1
    if [ ! -f "result_r$n.json" ]; then
      log "venv analyze missing result, fallback python3"
      python3 ops_helper.py analyze --alert "$A" --save "result_r$n.json" > /tmp/ah_r$n.out 2>&1
      cat /tmp/ah_r$n.out >> "$R"
      ls -la "result_r$n.json" >> "$R" 2>&1
    fi
    if RL=$(wait_new "$A" resolved "$br"); then
      log "RESOLVED $RL"
    else
      log "NO_RESOLVED within 90s"
    fi
    if [ "$f" = "down" ]; then
      sleep 30
      log "WAITED_30S auto-restart"
    fi
  else
    log "NO_FIRE $A within 90s"
    if [ "$f" = "down" ]; then
      sleep 30
      log "WAITED_30S auto-restart"
    fi
  fi
  log "==== ROUND $n END ===="
done
log "RUNNER_DONE"
