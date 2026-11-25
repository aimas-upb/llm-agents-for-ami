#!/bin/bash
#SBATCH --job-name=ami_capture_rerun
#SBATCH -A hria
#SBATCH --partition=h200
#SBATCH --gres=gpu:1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=96G
#SBATCH --time=04:00:00
#SBATCH --output=%x_%j.out
#SBATCH --error=%x_%j.err
# Same account, partition, node exclusions and resources as slurm_harness.sbatch (copy them
# from its header if they change there); only --time is shorter: a handful of episodes must
# not hold an H200 for 23 h if something hangs.
#SBATCH --exclude=ucsc-precis-h200-wn11,ucsc-precis-h200-wn16,dgxa100-ncit-wn01
#
# Re-run ONLY the curated episodes of one fep arm (H2, X2 or H2M1) with prompt capture on,
# into rerun.* run folders (Episode Replay Viewer). The episode lists are in
# tests/homebench/curated/fep_<ARM>.txt (tests/homebench/curated_selection.py writes them).
# This script sets what the arm needs, checks the checkout, runs slurm_harness.sbatch (which
# starts Ollama and the genre server, and runs the harness with --capture --out-prefix
# rerun.), then enforces a small disk budget. It submits nothing itself.
#
# Usage (from a directory for the job logs, e.g. $HOME/experiments/semantic/capture_jobs):
#
#   sbatch --export=ALL,ARM=H2   tests/simuhome/bench/slurm_capture_rerun.sbatch
#   sbatch --export=ALL,ARM=X2   tests/simuhome/bench/slurm_capture_rerun.sbatch
#   sbatch --export=ALL,ARM=H2M1 tests/simuhome/bench/slurm_capture_rerun.sbatch
#
# Variables (all optional except ARM):
#   ARM                 H2 | X2 | H2M1
#   REPO                the checkout; default per arm: $HOME/llm-agents-for-ami (H2, H2M1),
#                       $HOME/llm-agents-for-ami-xgr (X2: where the original X2 run was made)
#   ATTEMPT             records go to $OUT_ROOT/<attempt>/rerun.<name>/ (default capture). A
#                       folder that exists keeps its episodes (the harness skips them, so
#                       they get no trace): re-submit with another ATTEMPT, e.g. capture2
#   MAX_EPISODES        refuse a list longer than this (default 8): the job's disk and GPU
#                       cost grow with it
#   DISK_BUDGET_MB      records + traces + the job's logs must fit in this (default 30)
#   GENRE_MODEL_DIR     weights of the genre server; default per arm (see below)
#   PYTHON, OUT_ROOT    as in slurm_harness.sbatch
#
# Per arm (what the original run used; see work/reports/experimente_complet.md):
#   H2    homebench.ecai.M3.pv-genre-v2   DeepSeek-R1-Distill-Qwen-7B from $HOME/hf_models
#   X2    homebench.ecai.M3.pv-xgrammar   same weights; needs xgrammar in the venv and
#                                         xgrammar_decoding.py in the checkout
#   H2M1  homebench.ecai.M1.pv-genre-v2   Qwen3-8B downloaded to the node's /tmp (the home
#                                         quota has no room for 16 GB), GENRE_MAX_TOKENS
#                                         10240, BENCH_REQUEST_TIMEOUT 1500
set -euo pipefail

ARM="${ARM:?set ARM=H2|X2|H2M1}"
PYTHON="${PYTHON:-$HOME/venvs/ami-semantic/bin/python}"
OUT_ROOT="${OUT_ROOT:-$HOME/experiments/semantic/harness}"
ATTEMPT="${ATTEMPT:-capture}"
MAX_EPISODES="${MAX_EPISODES:-8}"
DISK_BUDGET_MB="${DISK_BUDGET_MB:-30}"
PREFIX="rerun."

# --- 1. what the arm needs ---------------------------------------------------------------
case "$ARM" in
  H2)
    REPO="${REPO:-$HOME/llm-agents-for-ami}"
    VARIANT=tests/homebench/variants/homebench.ecai.M3.pv-genre-v2.yaml
    export GENRE_MODEL_DIR="${GENRE_MODEL_DIR:-$HOME/hf_models/DeepSeek-R1-Distill-Qwen-7B}" ;;
  X2)
    REPO="${REPO:-$HOME/llm-agents-for-ami-xgr}"
    VARIANT=tests/homebench/variants/homebench.ecai.M3.pv-xgrammar.yaml
    export GENRE_MODEL_DIR="${GENRE_MODEL_DIR:-$HOME/hf_models/DeepSeek-R1-Distill-Qwen-7B}" ;;
  H2M1)
    REPO="${REPO:-$HOME/llm-agents-for-ami}"
    VARIANT=tests/homebench/variants/homebench.ecai.M1.pv-genre-v2.yaml
    export GENRE_HF_REPO=Qwen/Qwen3-8B
    export GENRE_MODEL_DIR="${GENRE_MODEL_DIR:-/tmp/hf_models/Qwen3-8B}"
    export GENRE_MAX_TOKENS=10240
    export BENCH_REQUEST_TIMEOUT=1500 ;;
  *) echo "ERROR: ARM must be H2, X2 or H2M1, got '$ARM'"; exit 2 ;;
esac
LIST="$REPO/tests/homebench/curated/fep_${ARM}.txt"
HARNESS_SBATCH="${HARNESS_SBATCH:-$REPO/tests/simuhome/bench/slurm_harness.sbatch}"

# --- 2. preflight: fail now, not after the GPU wait and the model load -----------------------
# The checkout must have the capture commit (a harness without --capture would run the
# episodes and write no traces), the list, and for X2 the xgrammar module.
[ -f "$LIST" ] || { echo "ERROR: no episode list $LIST (pull the commit that adds tests/homebench/curated/)"; exit 2; }
EPISODES=$(grep -v '^[[:space:]]*$' "$LIST" | paste -sd, -)
COUNT=$(grep -vc '^[[:space:]]*$' "$LIST" || true)
[ "$COUNT" -ge 1 ] || { echo "ERROR: $LIST is empty: nothing to re-run for $ARM"; exit 2; }
[ "$COUNT" -le "$MAX_EPISODES" ] || { echo "ERROR: $COUNT episodes in $LIST, over MAX_EPISODES=$MAX_EPISODES"; exit 2; }
[ -f "$HARNESS_SBATCH" ] || { echo "ERROR: missing $HARNESS_SBATCH"; exit 2; }
( cd "$REPO" && "$PYTHON" -m tests.simuhome.bench.harness --help 2>&1 | grep -q -- '--capture' ) \
  || { echo "ERROR: the harness in $REPO has no --capture: it lacks the capture commit"; exit 2; }
if [ "$ARM" = X2 ]; then
  [ -f "$REPO/ami_agents/agents/user_assistant/utils/xgrammar_decoding.py" ] \
    || { echo "ERROR: $REPO has no xgrammar_decoding.py (the X2 code)"; exit 2; }
  "$PYTHON" -c 'import xgrammar' 2>/dev/null || { echo "ERROR: xgrammar is not installed in $PYTHON"; exit 2; }
fi
echo "arm: $ARM  repo: $REPO  episodes ($COUNT): $EPISODES  out: $OUT_ROOT/$ATTEMPT  budget: ${DISK_BUDGET_MB} MB"

# --- 3. the run: slurm_harness.sbatch with capture on and the re-run prefix ------------------
# A child process, not `source`: its `set -e` and its EXIT trap (which stops Ollama and the
# genre server) stay inside it, and this script still gets to enforce the budget after a
# failure. SLURM_JOB_ID and the environment are inherited.
export REPO PYTHON OUT_ROOT ATTEMPT VARIANT EPISODES
export CAPTURE=1 OUT_PREFIX="$PREFIX" WORKERS=1
rc=0
bash "$HARNESS_SBATCH" || rc=$?
echo "=== slurm_harness.sbatch exit $rc"

# --- 4. disk budget ------------------------------------------------------------------------
# What this job leaves behind: the run folder (records, scores, traces) and the job folder
# (Ollama and genre-server logs; ollama.log alone was 16 MB in the full runs). Logs over
# 2 MB are cut to their last 3000 lines first; the records and traces are never touched.
NAME="${PREFIX}$(basename "$VARIANT" .yaml)"
RUN_DIR="$OUT_ROOT/$ATTEMPT/$NAME"
JOB_DIR="$OUT_ROOT/jobs/${SLURM_JOB_ID:-nojob}"
if [ -d "$JOB_DIR" ]; then
  find "$JOB_DIR" -type f \( -name '*.log' -o -name '*.err' -o -name '*.out' \) -size +2M -print0 |
    while IFS= read -r -d '' f; do tail -n 3000 "$f" > "$f.cut" && mv "$f.cut" "$f"; done
fi
used_mb=$(du -smc "$RUN_DIR" "$JOB_DIR" 2>/dev/null | tail -1 | cut -f1)
traces=$(ls "$RUN_DIR"/_trace/*.trace.json 2>/dev/null | wc -l)
echo "disk: ${used_mb:-0} MB of ${DISK_BUDGET_MB} MB  (run folder $RUN_DIR, job folder $JOB_DIR)"
echo "traces: $traces of $COUNT episodes"
for f in "$RUN_DIR"/_trace/*.trace.json; do
  [ -e "$f" ] || continue
  "$PYTHON" -c 'import json,sys; t=json.load(open(sys.argv[1],encoding="utf-8")); c=t["capture"]; print("  %s calls=%s complete=%s" % (t["episode"], c["calls"], c["complete"]))' "$f"
done

# --- 5. verdict: the run's own failure first, then the budget, then missing traces ------------
[ "$rc" -eq 0 ] || exit "$rc"
if [ "${used_mb:-0}" -gt "$DISK_BUDGET_MB" ]; then
  echo "ERROR: ${used_mb} MB is over the ${DISK_BUDGET_MB} MB budget; files kept, copy them back and clean up"
  exit 3
fi
[ "$traces" -eq "$COUNT" ] || { echo "ERROR: $traces traces for $COUNT episodes (an episode that failed or was skipped has none)"; exit 4; }
echo "=== capture re-run $ARM done: $traces traces, ${used_mb} MB"
