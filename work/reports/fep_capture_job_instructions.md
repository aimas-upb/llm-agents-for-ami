# fep capture re-runs: H2, X2, H2-M1 (Episode Replay Viewer)

2026-11-26. Nothing in this file has been submitted: the jobs are for you to start. The
script, `tests/simuhome/bench/slurm_capture_rerun.sbatch`, was checked locally against a stub in
place of `slurm_harness.sbatch` (section 7); it has not run on fep.

## 1. What runs

Only the curated episodes of each GENRE / XGrammar arm, with prompt capture on, into
`rerun.*` run folders (the original `fep.*` runs are never written to). The lists come from
`tests/homebench/curated_selection.py` (`work/reports/curated_selection.md` says why each
episode is in):

| arm | config (`tests/homebench/variants/`) | list | episodes |
|---|---|---|---|
| H2 | `homebench.ecai.M3.pv-genre-v2.yaml` | `tests/homebench/curated/fep_H2.txt` | 3 |
| X2 | `homebench.ecai.M3.pv-xgrammar.yaml` | `tests/homebench/curated/fep_X2.txt` | 3 |
| H2-M1 | `homebench.ecai.M1.pv-genre-v2.yaml` | `tests/homebench/curated/fep_H2M1.txt` | 2 |

(Counts as of the seed-2026 default; `cat` the files for the ids. After a `--pick` the lists
grow, and the script refuses more than 8 per arm.)

Each job is one `sbatch` of `slurm_capture_rerun.sbatch`, which sets the arm's settings (the
ones the original run used: same weights, 4 beams; H2-M1 with `GENRE_MAX_TOKENS=10240`,
`BENCH_REQUEST_TIMEOUT=1500` and Qwen3-8B downloaded to the node's `/tmp`), checks the
checkout, runs `slurm_harness.sbatch` with `CAPTURE=1 OUT_PREFIX=rerun. WORKERS=1`, and then
enforces the disk budget (section 5). Results land in
`$HOME/experiments/semantic/harness/capture/rerun.<config name>/`.

## 2. Before submitting: the code must be on fep

The jobs need the capture commit (`45bde6c2`, not pushed when this was written: the branch
was one commit ahead of origin) and the commit that adds `tests/homebench/curated/` and
this script. On this machine:

```bash
git push origin ami-hmas-semantic-fep
```

On fep, the checkout the original H2 and H2-M1 runs used:

```bash
cd ~/llm-agents-for-ami && git pull origin ami-hmas-semantic-fep
```

**X2 needs a decision from you.** The original X2 run was made from a separate checkout,
`~/llm-agents-for-ami-xgr`, because the XGrammar code (`xgrammar_decoding.py`,
`homebench.ecai.M3.pv-xgrammar.yaml`, the `goal_structuring_variants.py` change) was not
committed on this branch at the time (it is still untracked in this worktree). The job
needs a checkout that has **both** that code and the capture commit. Either bring the two
commits into the xgr checkout (`git fetch` + `git cherry-pick`), or commit the XGrammar files
on this branch first and pull it everywhere. The script stops before doing any work if
`xgrammar_decoding.py`, `import xgrammar` or `--capture` is missing, so a wrong checkout costs
a few seconds, not a GPU slot. I could not look at fep, so which of the two is easier there is
yours to judge.

## 3. Submit

From a directory for the job logs (they are small; this keeps them out of the repo):

```bash
ssh fep
mkdir -p ~/experiments/semantic/capture_jobs && cd ~/experiments/semantic/capture_jobs
S=~/llm-agents-for-ami/tests/simuhome/bench/slurm_capture_rerun.sbatch

sbatch --export=ALL,ARM=H2   $S
sbatch --export=ALL,ARM=H2M1 $S
sbatch --export=ALL,ARM=X2,REPO=$HOME/llm-agents-for-ami-xgr $S     # see section 2
```

The job ids are printed. The queue allowed two jobs at once on 2026-11-20, so the third may
wait. Time limit is 4 h per job (the original runs: 38-99 s per episode on average, 977 s the
slowest H2-M1 episode, so a handful of episodes should take well under an hour; model
loading and, for H2-M1, the 16 GB download are on top and were not measured for this script).

Watch:

```bash
squeue -u $USER
tail -f ~/experiments/semantic/capture_jobs/ami_capture_rerun_<jobid>.out
sacct -j <jobid> --format=JobID,State,Elapsed,ExitCode
```

A finished job ends with `=== capture re-run <ARM> done: <n> traces, <m> MB`. Exit codes: 2 =
refused before running (wrong ARM, missing list, over `MAX_EPISODES`, checkout without capture
or xgrammar), 3 = over the disk budget, 4 = fewer traces than episodes (an episode failed or
was skipped), anything else = the harness's own exit code.

## 4. Copy the capture files back

The ssh alias `fep` and the layout are those of the earlier copies. From the repo root on this
machine (Git Bash; the destination folders are the `rerun.*` names, next to the `fep.*` ones):

```bash
H=tests/homebench/results/harness
mkdir -p $H/rerun.homebench.ecai.M3.pv-genre-v2 $H/rerun.homebench.ecai.M3.pv-xgrammar \
         $H/rerun.homebench.ecai.M1.pv-genre-v2

scp -r "fep:experiments/semantic/harness/capture/rerun.homebench.ecai.M3.pv-genre-v2/." $H/rerun.homebench.ecai.M3.pv-genre-v2/
scp -r "fep:experiments/semantic/harness/capture/rerun.homebench.ecai.M3.pv-xgrammar/."  $H/rerun.homebench.ecai.M3.pv-xgrammar/
scp -r "fep:experiments/semantic/harness/capture/rerun.homebench.ecai.M1.pv-genre-v2/."  $H/rerun.homebench.ecai.M1.pv-genre-v2/
```

Each folder holds the records, the scores, `run.json`, `gpu.txt` and `_trace/` (the traces,
`episode-trace/1`, see `tests/simuhome/bench/trace_contract.md`). The job logs are optional:

```bash
scp "fep:experiments/semantic/harness/jobs/<jobid>/genre_server.log" "fep:experiments/semantic/harness/jobs/<jobid>/mem.log" \
    "fep:experiments/semantic/capture_jobs/ami_capture_rerun_<jobid>.out" $H/rerun.homebench.ecai.M3.pv-genre-v2/_job/   # mkdir it first
```

Then, locally, regenerate the report: its section 5 lists every re-run episode with the
original run's verdict next to the re-run's, the number of captured calls and whether the
trace says it is complete:

```bash
venv/Scripts/python.exe -m tests.homebench.curated_selection
```

A re-run is not the original: another day, another node, and the verdict can differ (the
original runs differ from each other on 4-16% of episodes). Section 5 of the report shows it
per episode, and the viewer labels these runs "re-run" (`rerun` in the trace).

## 5. Disk budget

Per job, `DISK_BUDGET_MB` (default 30) covers everything the job leaves behind: the run folder
(records, scores, traces) and the job folder (`$OUT_ROOT/jobs/<jobid>`: Ollama and genre
server logs, memory log, the config copy). How it is kept small:

- only the list's episodes run, and the script refuses more than `MAX_EPISODES` (8);
- the model weights are not stored in the home quota: H2 and X2 use the weights already in
  `$HOME/hf_models`, H2-M1 downloads Qwen3-8B to the node's `/tmp` (as the 2026-11-20 runs did);
- logs over 2 MB are cut to their last 3000 lines at the end of the job (`ollama.log` was 16 MB
  in the full runs); records and traces are never touched;
- at the end the job prints its size, and exits 3 when it is over the budget (the files are
  kept, nothing is deleted).

For scale: the whole original runs were 17 MB (H2, 400 episodes), 17 MB (X2) and 33 MB
(H2-M1) with no traces; the traces measured on the laptop were 57-98 KB for one-part
episodes (`work/reports/capture_validation_laptop.md`). The GENRE arms were not measured: the
thinking is long (H2-M1: up to 10240 tokens per call), so a trace may be a few hundred KB;
that is an estimate, the job's own `disk:` line is the measurement.

## 6. Re-submitting, or adding episodes

- A folder that exists keeps its episodes, and the harness skips them, so they get no trace:
  re-submit with a new attempt, `--export=ALL,ARM=H2,ATTEMPT=capture2`, and copy from
  `.../harness/capture2/...`.
- To add hand-picked episodes: locally
  `venv/Scripts/python.exe -m tests.homebench.curated_selection --pick id1,id2 --pick-arms M3,G2,H2,X2`,
  commit the changed lists, `git pull` on fep, submit again with a new `ATTEMPT`. The job
  always runs the whole `fep_<ARM>.txt` (it reads nothing else), so the episodes already
  captured run again under the new attempt; that is the price of one list per arm.

## 7. What was checked, and what was not

Checked here: `bash -n` on the script; the script run against a stub `slurm_harness.sbatch`
for the normal path (the stub receives `CAPTURE=1`, `OUT_PREFIX=rerun.`, the episode list,
the arm's variant, `WORKERS=1`; a 3 MB log is cut; the 3 traces are counted and their
`complete` flag printed), a missing trace (exit 4), an over-budget job (exit 3), a list over
`MAX_EPISODES` (exit 2), an unknown arm (exit 2), a failing harness (its exit code kept), and
the X2 preflight refusing a venv without `xgrammar`.

Not checked: anything on fep. No `sbatch`, no real genre server, no GPU, the XGrammar and
H2-M1 settings come from the earlier runs' records and the notes in
`tests/homebench/prompt-variants.md`, not from a run of this script. The capture path through
`genre_server` (`extra_body` carrying the goal context) is covered only by the unit test
against a mock endpoint (`capture_validation_laptop.md`, section 6): this is the first time
it meets the real server, so look at the first trace of each arm before trusting the rest.
