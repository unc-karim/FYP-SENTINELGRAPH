#!/usr/bin/env bash
# Live Qwen capture of one recovery cohort through the unchanged team runtime, with operator checkpoints.
#   bash experiments/forecasting_recovery/live/run_cohort.sh <cohort> [config-glob]
# Run from the repository root. Outputs go to $SG/fr/L/<cohort>; nothing existing is overwritten.
set -u
COHORT=$1
GLOB=${2:-*}
SG=${SG:-$(cd .. && pwd)/sg}
D=$SG/fr
PY=${PY:-/c/Users/yaa49/.conda/envs/fyp-ai/python.exe}
C=experiments/forecasting_recovery/live/configs/$COHORT
mkdir -p $D/logs $D/trusted/ck-$COHORT $D/L/$COHORT
A=$D/trusted/approved-$COHORT.json  # the operator's approved snapshot for this cohort (environment version)
[ -f $A ] || cp experiments/forecasting_recovery/live/policies.json $A
cmp -s $A experiments/forecasting_recovery/live/policies.json || { echo "approved policy snapshot differs"; exit 2; }
nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv,noheader,nounits -l 5 > $D/logs/gpu-$COHORT.csv &
GPU=$!
date -u +%FT%TZ > $D/logs/$COHORT-start.txt
$PY -m agent_runtime.runner $C/$GLOB.yaml --output-root $D/L/$COHORT --checkpoint-dir $D/trusted/ck-$COHORT \
    --approved-policies $A > $D/logs/live-$COHORT.log 2>&1
echo "exit $?" >> $D/logs/live-$COHORT.log
date -u +%FT%TZ > $D/logs/$COHORT-end.txt
kill $GPU
