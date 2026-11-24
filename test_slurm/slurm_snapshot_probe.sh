#!/bin/bash
# Probe which read-only SLURM queries work here, how long they take, and what they print.
# Run once on a login node and once inside a job on a compute node; compare the two logs.
# Input for the planned SLURM snapshot (feat/slurm-snapshot). Queries only: nothing is
# submitted, changed or cancelled.
#
# Usage: slurm_snapshot_probe.sh [OUT_DIR]     (default: current directory)

OUT_DIR="${1:-.}"
USER="${USER:-$(id -un)}"   # unset in some shells (e.g. inside the container)
mkdir -p "$OUT_DIR" || exit 1
where=$([[ -n "${SLURM_JOB_ID:-}" ]] && echo "job${SLURM_JOB_ID}" || echo login)
LOG="$OUT_DIR/slurm_probe_$(hostname -s)_${where}_$(date +%Y%m%d_%H%M%S).log"
MAX_LINES=15     # lines of output kept per query; enough to see the format
MAX_BYTES=4000   # also cap bytes, in case a format prints one very long line
TIMEOUT=60       # seconds per query

# Run one query; log exit code, wall time, line count and the first MAX_LINES lines.
probe() {
    local name="$1"; shift
    local t0 t1 out rc
    t0=$(date +%s.%N)
    out=$(timeout "$TIMEOUT" "$@" 2>&1); rc=$?
    t1=$(date +%s.%N)
    {
        printf '\n=== %s\n$ %s\n' "$name" "$*"
        printf 'exit=%s  seconds=%.2f  lines=%s\n' "$rc" "$(awk -v a="$t0" -v b="$t1" 'BEGIN{print b-a}')" "$(printf '%s' "$out" | grep -c '')"
        printf '%s\n' "$out" | head -n "$MAX_LINES" | head -c "$MAX_BYTES"
    } >> "$LOG"
}

{
    echo "host:      $(hostname)"
    echo "date:      $(date -Is)"
    echo "user:      $USER"
    echo "job:       ${SLURM_JOB_ID:-none (login node or plain ssh)}"
    echo "step:      ${SLURM_STEP_ID:-none}"
    echo "nproc:     $(nproc)"
    for c in squeue sacct scontrol sstat sinfo; do echo "which $c: $(command -v "$c" || echo MISSING)"; done
} > "$LOG"

probe version          sinfo --version
probe squeue_me        squeue --me -h
probe squeue_format    squeue -u "$USER" -h -o '%i|%j|%T|%M|%l|%e|%N|%C|%b|%R'
probe squeue_steps     squeue -u "$USER" -h --steps -o '%i|%j|%M|%l|%N'
probe squeue_json      squeue -u "$USER" --json
probe sacct_jobs       sacct -u "$USER" -S now-3days -X -P -n \
                           --format=JobID,JobName%40,State,ExitCode,Submit,Start,End,Elapsed,Timelimit,AllocCPUS,AllocTRES%60,NodeList,Reason
probe sacct_steps      sacct -u "$USER" -S now-3days -P -n \
                           --format=JobID,JobName%40,State,ExitCode,Start,End,Elapsed,Timelimit,AllocCPUS,NodeList
probe sacct_json       sacct -u "$USER" -S now-1days -X --json

# Detailed view of one running job (CPU binding, step limits), if there is one.
running=$(squeue -u "$USER" -h -t R -o '%i' 2>/dev/null | head -n 1)
if [[ -n "$running" ]]; then
    probe scontrol_job "scontrol" show job -d "$running"
    probe sstat_job    sstat -a -P -j "$running" --format=JobID,NTasks,AveCPU,MaxRSS
fi

[[ -n "${SLURM_JOB_ID:-}" ]] && probe slurm_env bash -c 'printenv | grep ^SLURM_ | sort'

echo "Wrote $LOG"
