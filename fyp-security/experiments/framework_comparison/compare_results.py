"""Inspect completed live runs and compare their actual wire requests."""

import json
import copy
from pathlib import Path
from uuid import uuid4

from common.config.settings import ROOT
from common.utilities.run_metadata import write_json
from experiments.framework_comparison.transport import comparable_request

FRAMEWORKS = ("langgraph", "microsoft_agent_framework")


def comparable_model_listing(listing: dict) -> dict:
    result = copy.deepcopy(listing)
    for model in result.get("data", []):
        model.pop("created", None)
    return result


def compare_runs(run_directories: dict[str, Path]) -> dict:
    results = {}
    metadata = {}
    traces = {}
    for framework in FRAMEWORKS:
        path = run_directories[framework]
        result = json.loads((path / "result.json").read_text(encoding="utf-8"))
        meta = json.loads((path / "run_metadata.json").read_text(encoding="utf-8"))
        if result["framework"] != framework or result["status"] != "success" or not result["live_model"]:
            raise ValueError("Comparison requires a successful, correctly identified live run from each framework")
        results[framework] = result
        metadata[framework] = meta
        traces[framework] = [{**trace, "requests": [comparable_request(request) for request in trace["requests"]]}
                             for trace in result["request_traces"]]
    first, second = FRAMEWORKS
    checks = {
        "same_contract": metadata[first]["contract_sha256"] == metadata[second]["contract_sha256"],
        "same_fixture_hashes": metadata[first]["fixture_sha256"] == metadata[second]["fixture_sha256"],
        "same_observed_model": comparable_model_listing(metadata[first]["server_observed"]["models"]) == comparable_model_listing(metadata[second]["server_observed"]["models"]),
        "same_actual_requests_except_call_ids": traces[first] == traces[second],
        "same_scenario_results": results[first]["scenarios"] == results[second]["scenarios"],
        "same_history_results": results[first]["history"] == results[second]["history"],
    }
    return {"run_directories": {framework: str(path) for framework, path in run_directories.items()},
            "fairness": checks, "all_checks_passed": all(checks.values()),
            "repeat": {framework: result["repeat"] for framework, result in results.items()},
            "normalization": "Request traces replace only incidental tool correlation IDs. Model-list identity omits the response's created timestamp. Actual prompts, results and model metadata are retained.",
            "perfect_determinism_claimed": False}


def latest_run(framework: str) -> Path:
    paths = list((ROOT / f"experiments/framework_comparison/{framework}/outputs").glob("run_*/result.json"))
    if not paths:
        raise FileNotFoundError(f"Run the {framework} experiment first")
    # Do not skip a newer failed run and silently substitute an older success.
    return max(paths, key=lambda path: path.stat().st_mtime_ns).parent


def main() -> None:
    comparison = compare_runs({framework: latest_run(framework) for framework in FRAMEWORKS})
    output = ROOT / f"experiments/framework_comparison/outputs/comparison_{uuid4()}"
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "comparison.json", comparison)
    print(f"Comparison: {output / 'comparison.json'}")
    print(json.dumps(comparison["fairness"], indent=2))
    if not comparison["all_checks_passed"]:
        raise SystemExit("Actual traces or outcomes differ; inspect the saved runs before claiming equivalence")


if __name__ == "__main__":
    main()
