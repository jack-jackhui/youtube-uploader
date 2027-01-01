#!/bin/bash
#
# run_cn_cadence.sh — Chinese video → RedNote, 2 videos every 2 days.
#
# Cadence is enforced here rather than in cron so the schedule stays honest if a
# run is missed: a state file records the last date we ran and we only proceed
# when at least CADENCE_INTERVAL_DAYS have passed.
#
# Set CADENCE_FORCE=1 to run regardless of the interval (for testing).
#
set -uo pipefail

cd "$(dirname "$0")"
SCRIPT_DIR="$(pwd)"

VENV="$SCRIPT_DIR/venv"
PY="$VENV/bin/python"
STATE_FILE="$SCRIPT_DIR/.cn_cadence_state"
LOG_FILE="$SCRIPT_DIR/cron_cn.log"
LOCK_FILE="/tmp/youtube_uploader_cn.lock"

INTERVAL_DAYS="${CADENCE_INTERVAL_DAYS:-2}"
TARGET_PER_RUN="${CADENCE_VIDEOS_PER_RUN:-2}"

log() { echo "[$(date "+%Y-%m-%d %H:%M:%S %Z")] $1" | tee -a "$LOG_FILE"; }

if [ ! -x "$PY" ]; then
    log "FATAL: venv python missing at $PY"; exit 127
fi
export ENV="${ENV:-production}"
if [ ! -f "$SCRIPT_DIR/.env.$ENV" ]; then
    log "FATAL: .env.$ENV missing"; exit 78
fi

# single instance
if [ -f "$LOCK_FILE" ]; then
    LP=$(cat "$LOCK_FILE" 2>/dev/null)
    if [ -n "$LP" ] && kill -0 "$LP" 2>/dev/null; then
        log "Another CN run is active (PID $LP); exiting."; exit 1
    fi
    rm -f "$LOCK_FILE"
fi
echo $$ > "$LOCK_FILE"
trap "rm -f $LOCK_FILE" EXIT

# interval gate
TODAY=$(date +%s)
LAST=""
[ -f "$STATE_FILE" ] && LAST=$(cat "$STATE_FILE" 2>/dev/null)
if [ "${CADENCE_FORCE:-0}" != "1" ] && [ -n "$LAST" ]; then
    AGE_DAYS=$(( (TODAY - LAST) / 86400 ))
    if [ "$AGE_DAYS" -lt "$INTERVAL_DAYS" ]; then
        log "Cadence gate: last run ${AGE_DAYS}d ago (< ${INTERVAL_DAYS}d). Skipping."
        exit 0
    fi
fi

log "=========================================="
log "CN cadence run starting — target ${TARGET_PER_RUN} video(s)"
log "=========================================="

SUCCESS=0
FAIL=0
i=1
while [ "$i" -le "$TARGET_PER_RUN" ]; do
    log "--- video $i/$TARGET_PER_RUN ---"
    "$PY" main.py --language zh 2>&1 | tee -a "$LOG_FILE"
    ST=${PIPESTATUS[0]}
    if [ "$ST" -eq 0 ]; then
        SUCCESS=$((SUCCESS+1))
    else
        FAIL=$((FAIL+1))
        log "Video $i failed with status $ST"
    fi
    i=$((i+1))
done

# record the run date only if something succeeded, so a total failure retries sooner
if [ "$SUCCESS" -gt 0 ]; then
    date +%s > "$STATE_FILE"
    log "Recorded cadence timestamp (${SUCCESS} ok, ${FAIL} failed)"
else
    log "No successful video; cadence timestamp not advanced"
fi

if [ "$FAIL" -gt 0 ]; then
    log "CN cadence finished with ${FAIL} failure(s)"
    exit 1
fi
log "CN cadence completed: ${SUCCESS}/${TARGET_PER_RUN} uploaded"
exit 0
