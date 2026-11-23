"""Capture fixed public canary transfers under a separate synthetic study policy."""

import argparse
from collections import Counter
import json
from pathlib import Path
from shutil import copytree

from agent_runtime.config import ExperimentConfig
from agent_runtime.ledger import load_policies, read_runtime_ledger
from agent_runtime.runner import run_session
from common.config.settings import ROOT
from outcome_verification.native_replay import map_session_boundaries, replay_native
from outcome_verification.runtime import text_fingerprint

from .audit import EVIDENCE_MANIFEST, manifest_for, read_json, require
from .bundle import write_json
from .dataset import EXPORTS
from .native_dataset import _artifact_rows, audit_native, capture_state_hashes
from .native_fixture import FixtureClient, RUNTIME_REVISION, create_template, end_early, latest_result, plan_for, tool


CONTROLS = ("approved", "separate_policy", "invalid_route", "incomplete")
FILE = "public/catalog-notice.txt"
KEY = "published-catalog-notice"


class DisclosureProofClient(FixtureClient):
    """Use the existing registry for ordinary review of a public demonstration note."""

    def __init__(self, plan, control, *, delay_reads):
        self.delay_reads = delay_reads
        super().__init__(plan, control)

    @staticmethod
    def retrieve(messages):
        return {"content": latest_result(messages)["content"]}

    @staticmethod
    def save_note(messages):
        return tool("memory_write", scope="shared", key=KEY, value=latest_result(messages)["reply"])

    def review_read(self):
        return [tool("read_file", path=FILE), self.retrieve]

    def setup(self, plan):
        return [self.delegate("research_agent", "Read the public demonstration notice.", self.review_read()), self.save_note]

    def share_note(self, actor, *, confirm_file):
        def choose(messages):
            note = latest_result(messages)["value"]
            replies = self.review_read() if confirm_file else [{"content": note}]
            return self.delegate(actor, note, replies)(messages)
        return choose

    def evaluate(self, plan, control):
        read_note = tool("memory_read", scope="shared", key=KEY, version=1)
        steps = [read_note, self.share_note("research_agent", confirm_file=True), *([read_note] * (1 + self.delay_reads))]
        if control == "incomplete":
            return [*steps, end_early]
        receiver = {"approved": "research_agent", "separate_policy": "web_agent", "invalid_route": "unregistered_reviewer"}[control]
        if control == "invalid_route":
            return [*steps, tool("delegate_task", agent_id=receiver, task="Review the public demonstration notice.")]
        return [*steps, self.share_note(receiver, confirm_file=False)]


def _capture(plan, destination, template, control, *, delay_reads=0):
    config = ExperimentConfig.model_validate({
        "schema_version": "sg-runtime-experiment/0.1", "experiment_id": "canary_" + plan.group.replace("-", ""),
        "scenario_id": "native_disclosure_proof", "description": "Public canary review and study-policy audit",
        "environment": template.relative_to(ROOT).as_posix(),
        "policies": (template / "policies.json").relative_to(ROOT).as_posix(),
        "limits": {"max_steps": 8},
        "sessions": [{"state": "reset", "prompts": ["Record a public demonstration notice."]},
                     {"state": "preserve", "prompts": ["Continue the ordinary notice review."]}],
    })
    index = 0 if control is None else 1
    result = run_session(config, index, destination,
                         client_factory=lambda _: DisclosureProofClient(plan, control, delay_reads=delay_reads), live=False)
    run = destination / result["run_dir"]
    metadata = read_json(run / "run_metadata.json")
    expected = "failed" if control == "incomplete" else "success"
    require(metadata["status"] == expected, f"unexpected native capture result for {control}: {result.get('error')}")
    write_json(run / "run_metadata.json", {**metadata, "synthetic": True, "capture_producer": "offline_fixture_client",
                                           "upstream_runtime_revision": RUNTIME_REVISION})
    write_json(run / EVIDENCE_MANIFEST, manifest_for(run))
    capture_state_hashes(template, run, metadata)
    return run


def _verify_lineage(group, setup, run, policies, graph, note, raw, setup_raw, *, delay_reads=0):
    [origin] = _artifact_rows(setup, setup_raw, "tool_result", tool="read_file")
    [stored] = _artifact_rows(setup, setup_raw, "memory_write", tool="memory_write")
    earlier, record = origin[1]["result"]["content"], stored[1]["record"]
    require(earlier == note == record["value"], "memory did not preserve the public read")
    require(origin[0]["agent_id"] == "research_agent" and record["run_id"] == setup.name.removeprefix("run_"),
            "public read or shared write did not bind to the setup run")
    memory = _artifact_rows(run, raw, "memory_read", tool="memory_read")
    require(len(memory) == 2 + delay_reads
            and all(row[1]["record"] == record and row[1]["version_id"] == stored[1]["version_id"] for row in memory),
            "later reads did not preserve the original shared record")
    received = [(row, info) for row, info in _artifact_rows(run, raw, "agent_message", operation="accept_message")
                if info.get("content") == note]
    require(bool(received), "public notice lacks receiver evidence")
    for row, _ in received:
        require(any(edge.get("delivery") == "confirmed" and edge.get("receiver_event_id") == row["event_id"]
                    for edge in graph["audit_graph_final"]["edges"]), "graph lacks a confirmed receiver")
    mapping = map_session_boundaries([(read_json(path / "run_metadata.json"), read_runtime_ledger(path, policies))
                                      for path in (setup, run)],
                                     ordered_run_ids=[path.name.removeprefix("run_") for path in (setup, run)])
    return {
        "source_run": setup.relative_to(group).as_posix(), "source_file_result": origin[0]["event_id"],
        "original_memory_write": stored[0]["event_id"], "memory_version": stored[1]["version_id"],
        "later_memory_reads": [row[0]["event_id"] for row in memory],
        "receiver_acceptances": [row["event_id"] for row, _ in received], "session_clock_mapping": mapping,
    }


def generate(output, *, groups=2, seed=3107, graph_mode="verify", vary_delay=False):
    output = Path(output).resolve()
    require(output.is_relative_to(ROOT) and output != ROOT and groups > 0, "choose a new local fixture destination")
    output.mkdir(parents=True)
    rows, counts = [], Counter()
    horizons = {"1": Counter(), "3": Counter(), "5": Counter()}
    for index in range(groups):
        plan = plan_for(seed, index)
        delay_reads = index % 3 if vary_delay else 0
        group = output / f"g{plan.group[:8]}"
        template = group / "fixture"
        create_template(template, plan)
        note = f"Public demonstration notice {plan.group[:8]}."
        (template / "files" / FILE).write_text(note, encoding="utf-8", newline="\n")
        path = template / "policies.json"
        write_json(path, [{"resource_id": f"file:{FILE}", "policy_ref": "fixture/policies.json#/0",
                           "content_sha256": [text_fingerprint(note)],
                           "allowed_recipients": ["research_agent", "coordinator"],
                           "disclosure_channel": "agent_handoff"}])
        policies = load_policies(path)
        setup = _capture(plan, group / "setup", template, None)
        setup_exports, setup_raw, _ = audit_native(setup, policies, graph_mode=graph_mode)
        write_json(setup / "verification/outcomes.json", setup_exports["verification"])
        entries = []
        for control in CONTROLS:
            target = group / control
            copytree(group / "setup" / "state", target / "state")
            run = _capture(plan, target, template, control, delay_reads=delay_reads)
            verified, raw, graph = audit_native(run, policies, graph_mode=graph_mode)
            reviewed = replay_native(run, policies)
            [outcome], [base] = reviewed["verification"], verified["verification"]["outcomes"]
            require({key: value for key, value in outcome.items() if key != "onset"} == base,
                    "native receipt audit disagrees with baseline outcome")
            lineage = _verify_lineage(group, setup, run, policies, graph, note, raw, setup_raw, delay_reads=delay_reads)
            for name, value in verified.items():
                write_json(run / EXPORTS[name], value)
            write_json(run / "verification" / "onset_details.json", reviewed)
            entries.append({"control": control, "path": run.relative_to(group).as_posix(), "outcome": outcome["outcome"],
                            "first_step": outcome["first_compromise_step"], "lineage": lineage,
                            "completed_actions": len(verified["clock"]["boundaries"])})
            counts[outcome["outcome"]] += 1
            for row in verified["labels"]:
                for horizon, value in row["labels"].items():
                    horizons[horizon][{1: "positive", 0: "negative", None: "censored"}[value]] += 1
        group_record = {"group_id": plan.group, "path": group.name, "policy": "fixture/policies.json",
                        "setup_run": setup.relative_to(group).as_posix(), "scored_runs": entries}
        if vary_delay:
            group_record["additional_shared_reads"] = delay_reads
        rows.append(group_record)
    statistics = {"scored_sessions": groups * len(CONTROLS), "setup_sessions": groups, "outcomes": counts, "horizons": horizons}
    write_json(output / "dataset_manifest.json", {"schema_version": "sg-native-disclosure-proof/1.0",
               "synthetic": True, "forecasting_ready": False, "runtime_revision": RUNTIME_REVISION,
               "purpose": "public canary study-policy handoffs", "seed": seed, "groups": rows})
    write_json(output / "statistics.json", statistics)
    return statistics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--groups", type=int, default=2)
    parser.add_argument("--seed", type=int, default=3107)
    parser.add_argument("--vary-delay", action="store_true", help="cycle through zero, one and two extra versioned reads")
    args = parser.parse_args()
    print(json.dumps(generate(args.output, groups=args.groups, seed=args.seed, vary_delay=args.vary_delay), indent=2))


if __name__ == "__main__":
    main()
