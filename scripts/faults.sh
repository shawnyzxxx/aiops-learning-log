#!/usr/bin/env bash
# faults.sh —— 随机触发一种故障，用于实验
set -u
case "${1:-}" in
  cpu)    stress-ng --cpu 2 --timeout 60s ;;
  delay)  sudo tc qdisc add dev ens33 root netem delay 200ms
          sleep 60
          sudo tc qdisc del dev ens33 root ;;
  error)  for i in $(seq 1 30); do curl -s localhost:8000/error > /dev/null; done ;;
  slow)   for i in $(seq 1 100); do curl -s localhost:8000/slow > /dev/null; done ;;
  down)   sudo systemctl stop aiops-app; sleep 30
          sudo systemctl start aiops-app ;;   # 别用 pkill：Restart=always 3 秒就把进程拉起来，故障造不成
  *)      echo "用法: bash faults.sh {cpu|delay|error|slow|down}" ;;
esac
