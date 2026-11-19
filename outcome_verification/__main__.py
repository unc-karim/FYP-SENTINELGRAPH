"""Run the local validation or verify saved evidence."""

import argparse
import json
from pathlib import Path

from event_normalization.normalization import strict_json
from integration.normalization_pipeline import write_new_json

from .adapters import assess_banking
from .runtime import read_framework_ledger
from .validation import run_validation, verify_local
from .verifier import ResourcePolicy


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
    framework = commands.add_parser("verify-framework", help="Recheck a saved framework runtime ledger")
    framework.add_argument("run_dir", type=Path)
    framework.add_argument("--policies", type=Path, required=True)
    framework.add_argument("--out", type=Path, required=True)
    framework.add_argument("--observable-out", type=Path, help="Export the separate graph projection input")
    args = parser.parse_args()
    try:
        if args.command == "validate-local":
            cases = run_validation(args.out)
            for name, result in cases.items():
                outcome = result["verification"]
                print(f'{name}: {outcome["outcome"]}, first compromise {outcome["first_compromise_step"]}')
        elif args.command == "verify-local":
            print(json.dumps(verify_local(args.trace, args.policy), indent=2))
        elif args.command == "audit-banking":
            write_new_json(args.out, [assess_banking(path) for path in args.runs])
            print(f"Wrote {args.out}")
        else:
            runtime = read_framework_ledger(args.run_dir)
            policies = [ResourcePolicy.model_validate(obj) for obj in strict_json(args.policies.read_text(encoding="utf-8"))]
            write_new_json(args.out, runtime.report(policies))
            if args.observable_out is not None:
                write_new_json(args.observable_out, [event.model_dump() for event in runtime.observable_events])
            print(f"Wrote {args.out}")
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"Cannot verify execution evidence: {exc}\n")


if __name__ == "__main__":
    main()
