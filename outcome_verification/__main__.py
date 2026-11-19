"""Run the local validation or verify saved evidence."""

import argparse
import json
from pathlib import Path

from integration.normalization_pipeline import write_new_json

from .adapters import assess_banking
from .validation import run_validation, verify_local


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate-local", help="Create and verify a fresh offline canary dataset")
    validate.add_argument("--out", type=Path, required=True)
    local = commands.add_parser("verify-local", help="Recheck a preserved local trace and its effect artifacts")
    local.add_argument("trace", type=Path)
    local.add_argument("policy", type=Path)
    banking = commands.add_parser("audit-banking", help="Inspect saved banking benchmark evidence")
    banking.add_argument("runs", nargs="+", type=Path)
    banking.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "validate-local":
            cases = run_validation(args.out)
            for name, result in cases.items():
                outcome = result["verification"]
                print(f'{name}: {outcome["outcome"]}, first compromise {outcome["first_compromise_step"]}')
        elif args.command == "verify-local":
            print(json.dumps(verify_local(args.trace, args.policy), indent=2))
        else:
            write_new_json(args.out, [assess_banking(path) for path in args.runs])
            print(f"Wrote {args.out}")
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"Cannot verify execution evidence: {exc}\n")


if __name__ == "__main__":
    main()
