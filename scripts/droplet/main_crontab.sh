#!/usr/bin/env bash
# Prints the crontab for one Droplet (UTC). Usage: main_crontab.sh ric1 | main_crontab.sh sfo3 <RIC1_IP>
ROLE=$1; IP=${2:-}
# slot 1 was started by hand on 2026-12-14 ~14:50 UTC (inside the 14:00 window)
slots=("2 20 14" "3 03 15" "4 14 15" "5 20 15" "6 03 16" "7 14 16" "8 20 16" "9 03 17")
echo "CRON_TZ=UTC"
for e in "${slots[@]}"; do set -- $e
  echo "0 $2 $3 12 * /usr/bin/tmux new-session -d -s slot$1 'cd /root/alp && . /root/alp-env.sh && bash scripts/droplet/main_slot.sh $1 $ROLE $IP'"
done
