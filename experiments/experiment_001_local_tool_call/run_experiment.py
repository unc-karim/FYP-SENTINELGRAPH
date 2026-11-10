"""Run from the repository root with `conda run -n fyp-ai python -m ...`."""

import argparse
import json
from pathlib import Path

from common.config.settings import ROOT, ExperimentSettings, ModelSettings, load_settings, repository_path
from experiments.experiment_001_local_tool_call.execution import run_experiment


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path,
                        default=ROOT / "experiments/experiment_001_local_tool_call/config.yaml")
    args = parser.parse_args()
    experiment = load_settings(args.config, ExperimentSettings)
    model = load_settings(repository_path(experiment.model_config_path), ModelSettings)
    run_dir = run_experiment(experiment, model)
    print(f"Run directory: {run_dir}")
    print(json.loads((run_dir / "result.json").read_text(encoding="utf-8"))["final_response"])


if __name__ == "__main__":
    main()
