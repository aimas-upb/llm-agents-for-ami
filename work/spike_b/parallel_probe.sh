#!/bin/bash
# Spike B scratch: 3 graph_dump processes at once, 2 episodes each, to a throwaway folder.
cd /c/Users/Vlad/Desktop/llm-agents-for-ami
OUT=tests/simuhome/results/_parallel_probe
rm -rf $OUT; mkdir -p $OUT
start=$(date +%s)
venv/Scripts/python.exe -m episode_viewer.graph_dump --suite simuhome --out $OUT/a --only qt1_feasible_seed_1 qt2_feasible_seed_48 > $OUT/a.log 2>&1 &
venv/Scripts/python.exe -m episode_viewer.graph_dump --suite simuhome --out $OUT/b --only qt1_infeasible_seed_19 qt4-1_feasible_seed_1 > $OUT/b.log 2>&1 &
venv/Scripts/python.exe -m episode_viewer.graph_dump --suite simuhome --out $OUT/c --only qt3_feasible_seed_46 qt4-3_feasible_seed_71 > $OUT/c.log 2>&1 &
wait
echo "wall seconds: $(( $(date +%s) - start ))" > $OUT/wall.txt
