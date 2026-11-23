"""Generate and check offline SentinelGraph synthetic execution datasets."""

import argparse
import json
from pathlib import Path

from .audit import audit_run, read_json
from .dataset import generate, verify_dataset
from .world import Config


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("generate", help="Generate matched control bundles to a new dataset directory")
    create.add_argument("--config", type=Path)
    create.add_argument("--out", type=Path, required=True)
    one = commands.add_parser("verify-run", help="Reconstruct and verify a saved run")
    one.add_argument("path", type=Path)
    all_runs = commands.add_parser("verify-dataset", help="Re-audit each run and its saved exports")
    all_runs.add_argument("path", type=Path)
    for command in (create, all_runs):
        command.add_argument("--workers", type=int, default=1, help="Processes for independent runs")
    for command in (create, one, all_runs):
        command.add_argument("--graph-mode", choices=("verify", "incremental"), default="verify",
                             help="Verify also compares each incremental graph cutoff to the full rebuild")
    args = parser.parse_args()
    try:
        if args.command == "generate":
            config = Config.model_validate(read_json(args.config)) if args.config else Config()
            result = generate(args.out, config, graph_mode=args.graph_mode, workers=args.workers)
        elif args.command == "verify-run":
            result = audit_run(args.path, graph_mode=args.graph_mode)["verification"]
        else:
            result = verify_dataset(args.path, graph_mode=args.graph_mode, workers=args.workers)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        parser.exit(2, f"Synthetic dataset check failed: {error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
