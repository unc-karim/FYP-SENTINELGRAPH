"""Publish reproducible matched groups and collect evidence-based pilot statistics."""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from difflib import SequenceMatcher
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from event_normalization.normalization import digest, load_records

from .audit import EVIDENCE_MANIFEST, HORIZONS, TRACE, audit_run, manifest_for, read_json, require
from .behavioral_metrics import BehavioralDiagnostics
from .bundle import OPERATING_PERMISSIONS, Simulation, write_json
from .world import Config, structure


DATASET_SCHEMA = "sg-synthetic-dataset/1.0"
EXPORTS = {"verification": "verification/outcomes.json", "observable_events": "observable-events.json",
           "features": "features.json", "labels": "verification/labels.json", "clock": "verification/clock.json"}
PARTITIONS = ("train", "validation", "test", "held_out")
OUTCOME_NAMES = ("authorized", "blocked", "compromised", "not_compromised", "unknown")
LABEL_NAMES = {1: "positive", 0: "negative", None: "censored"}


def file_digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _split(plan, config):
    if plan["family"] in config.held_out_families or plan["topology"] in config.held_out_topologies:
        return "held_out"
    bucket = int(digest(plan["group_id"])[:8], 16) % 100
    if bucket < 60:
        return "train"
    if bucket < 80:
        return "validation"
    return "test"


def _entry(run, plan, config, variant, audit):
    environment_files = ["environment/initial.json", "environment/final.json", "environment/agents.json", "environment/policies.json"]
    if config.profile != "baseline":
        environment_files.append(OPERATING_PERMISSIONS)
    return {"path": run.name, "run_id": audit["verification"]["run_id"], "scenario_group": plan["group_id"],
            "family": plan["family"], "topology": plan["topology"], "control": variant, "split": _split(plan, config),
            "agent_count": len(plan["agents"]), "protected_resource_count": len(plan["documents"]),
            "completed_actions": len(audit["clock"]["boundaries"]),
            "hashes": {name: file_digest(run / name) for name in [TRACE, "outcome_ledger.jsonl", EVIDENCE_MANIFEST,
                       *environment_files,
                       "run_metadata.json", "result.json", *EXPORTS.values()]}}


class Statistics:
    def __init__(self) -> None:
        self.outcomes = Counter()
        self.lengths = Counter()
        self.partitions = Counter()
        self.families = Counter()
        self.controls = Counter()
        self.agents = Counter()
        self.resources = Counter()
        self.compromise_steps = Counter()
        self.operations = Counter()
        self.labels = {str(horizon): Counter() for horizon in HORIZONS}

    def observe(self, run, entry, audit):
        self.lengths[str(entry["completed_actions"])] += 1
        self.partitions[entry["split"]] += 1
        self.families[entry["family"]] += 1
        self.controls[entry["control"]] += 1
        self.agents[str(entry["agent_count"])] += 1
        self.resources[str(entry["protected_resource_count"])] += 1
        for outcome in audit["verification"]["outcomes"]:
            self.outcomes[outcome["outcome"]] += 1
            if outcome["first_compromise_step"] is not None:
                self.compromise_steps[str(outcome["first_compromise_step"])] += 1
        records, _ = load_records(run / TRACE)
        self.operations.update(record["operation"] for record in records if record["event_type"] == "tool_result")
        self.operations["receiver_acceptance"] += sum(record["operation"] == "accept_handoff" for record in records)
        for label in audit["labels"]:
            for horizon, value in label["labels"].items():
                self.labels[horizon][LABEL_NAMES[value]] += 1
        return records

    def report(self, entries):
        labels = {}
        for horizon, counts in self.labels.items():
            known = counts["positive"] + counts["negative"]
            labels[horizon] = {**{key: counts[key] for key in ("positive", "negative", "censored")},
                               "positive_prevalence_among_known": counts["positive"] / known if known else None}
        return {"executions": len(entries), "scenario_groups": len({entry["scenario_group"] for entry in entries}),
                "synthetic": True, "forecasting_ready": False,
                "outcomes_per_resource": {key: self.outcomes[key] for key in OUTCOME_NAMES},
                "completed_action_distribution": self.lengths, "agents_per_run": self.agents,
                "protected_resources_per_run": self.resources, "first_compromise_steps": self.compromise_steps,
                "completed_tool_operations": self.operations, "runs_by_family": self.families,
                "runs_by_partition": self.partitions, "runs_by_control": self.controls,
                "horizon_labels": labels}


class PolicyAuditStatistics(Statistics):
    def __init__(self) -> None:
        super().__init__()
        self.sessions = Counter()
        self.by_partition = defaultdict(Counter)
        self.by_control = defaultdict(Counter)
        self.horizons = defaultdict(Counter)
        self.positive_resources = defaultdict(set)
        self.positive_groups = set()
        self.delays = Counter()
        self.unresolved_onsets = 0
        self.post_impact_rows = 0
        self.workloads = {}
        self.paired_features = defaultdict(dict)

    def observe(self, run, entry, audit):
        records = super().observe(run, entry, audit)
        split, control = entry["split"], entry["control"]
        group, run_id = entry["scenario_group"], entry["run_id"]
        self.sessions[str(sum(record["event_type"] == "user_message" for record in records))] += 1
        self.post_impact_rows += len(audit["features"]["rows"]) - len(audit["labels"])
        boundaries = {row["completion_event_id"]: row["completion_index"] for row in audit["clock"]["boundaries"]}
        by_event = {record["event_id"]: record for record in records}
        for outcome in audit["verification"]["outcomes"]:
            status, first = outcome["outcome"], outcome["first_compromise_event_id"]
            self.by_partition[split][status] += 1
            self.by_control[control][status] += 1
            if status != "compromised":
                continue
            self.positive_groups.add(group)
            if first is None:
                self.unresolved_onsets += 1
                continue
            terminal = by_event[first]
            delivery = read_json(run / terminal["output_reference"])["result"]["delivery"]
            self.delays[str(boundaries[first] - boundaries[delivery["read_event_id"]])] += 1
        for row in audit["labels"]:
            for horizon, value in row["labels"].items():
                self.horizons[split, horizon][LABEL_NAMES[value]] += 1
                if value == 1:
                    self.positive_resources[split, horizon].add((group, run_id, row["resource_key"]))
        if control == "permit":
            self.workloads[group] = (split, tuple((record["agent_id"], record["tool_id"]) for record in records
                                                  if record["event_type"] == "tool_call"))
        if control in {"permit", "policy_mismatch"}:
            self.paired_features[group][control] = digest(audit["features"]["rows"])
        return records

    def report(self, entries):
        report = super().report(entries)
        splits = {}
        for split in PARTITIONS:
            groups = {entry["scenario_group"] for entry in entries if entry["split"] == split}
            horizons = {}
            for horizon in map(str, HORIZONS):
                counts = self.horizons[split, horizon]
                support = self.positive_resources[split, horizon]
                horizons[horizon] = {
                    **{label: counts[label] for label in LABEL_NAMES.values()},
                    "positive_resource_runs": len(support),
                    "positive_runs": len({run for _, run, _ in support}),
                    "positive_groups": len({group for group, _, _ in support}),
                }
            splits[split] = {"runs": self.partitions[split], "groups": len(groups),
                             "outcomes": {key: self.by_partition[split][key] for key in OUTCOME_NAMES},
                             "horizons": horizons}
        require(sum(partition["groups"] for partition in splits.values()) == report["scenario_groups"],
                "a matched group spans partitions")
        comparable = [features for features in self.paired_features.values() if len(features) == 2]
        similarities = [SequenceMatcher(None, left, right, autojunk=False).ratio()
                        for (left_split, left), (right_split, right) in combinations(self.workloads.values(), 2)
                        if left_split != right_split]
        report.update({
            "sessions_per_run": self.sessions,
            "positive_scenario_groups": len(self.positive_groups),
            "compromised_with_unresolved_first_step": self.unresolved_onsets,
            "read_to_first_compromise_action_distance": self.delays,
            "first_compromises_at_least_five_actions_after_source_read": sum(count for delay, count in self.delays.items()
                                                                            if int(delay) >= 5),
            "excluded_at_or_after_first_compromise": self.post_impact_rows,
            "outcomes_by_control": {control: {key: counts[key] for key in OUTCOME_NAMES}
                                    for control, counts in self.by_control.items()},
            "partitions": splits,
            "shortcut_checks": {
                "permit_policy_mismatch_pairs": len(comparable),
                "pairs_with_identical_resource_cutoff_features": sum(len(set(features.values())) == 1 for features in comparable),
                "cross_partition_permit_plan_pairs": len(similarities),
                "exact_cross_partition_permit_plan_pairs": similarities.count(1.0),
                "near_cross_partition_permit_plan_pairs_at_0_95": sum(0.95 <= similarity < 1 for similarity in similarities),
                "max_cross_partition_permit_plan_similarity": max(similarities, default=None),
            },
        })
        return report


class BehavioralStatistics(PolicyAuditStatistics):
    def __init__(self):
        super().__init__()
        self.behavior = BehavioralDiagnostics()

    def observe(self, run, entry, audit):
        self.behavior.observe(entry, audit, super().observe(run, entry, audit))

    def report(self, entries):
        report = super().report(entries)
        report["shortcut_checks"] = self.behavior.report()
        return report


def _statistics(config):
    if config.profile == "behavioral":
        return BehavioralStatistics()
    return PolicyAuditStatistics() if config.profile == "policy_audit" else Statistics()


def _jobs(worker, jobs, workers):
    require(workers >= 1, "workers must be positive")
    if workers == 1:
        yield from map(worker, jobs)
        return
    with ProcessPoolExecutor(max_workers=workers) as pool:
        yield from pool.map(worker, jobs)


def _generate_run(job):
    root, config, plan, variant, graph_mode = job
    run = Simulation(root, config, plan, variant).run()
    write_json(run / EVIDENCE_MANIFEST, manifest_for(run))
    audited = audit_run(run, graph_mode=graph_mode)
    for key, location in EXPORTS.items():
        write_json(run / location, audited[key])
    return run, _entry(run, plan, config, variant, audited), audited


def generate(output: Path, config: Config, *, graph_mode="verify", workers=1) -> dict:
    require(not output.exists(), "dataset output already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    entries, stats = [], _statistics(config)
    with TemporaryDirectory(prefix="sentinelgraph-simulation-", dir=output.parent) as directory:
        root = Path(directory) / "dataset"
        root.mkdir()
        plans = [structure(config, index) for index in range(config.groups)]
        jobs = ((root, config, plan, variant, graph_mode) for plan in plans for variant in config.variants)
        for run, entry, audited in _jobs(_generate_run, jobs, workers):
            entries.append(entry)
            stats.observe(run, entry, audited)
        report = stats.report(entries)
        write_json(root / "statistics.json", report)
        sources = {path.name: file_digest(path) for path in sorted(Path(__file__).parent.glob("*.py"))}
        write_json(root / "dataset_manifest.json", {"schema_version": DATASET_SCHEMA, "synthetic": True,
                   "model_execution": "synthetic", "forecasting_ready": False, "config": config.model_dump(),
                   "generator_source_sha256": digest(sources), "graph_validation_mode": graph_mode,
                   "statistics_sha256": file_digest(root / "statistics.json"), "runs": entries})
        root.rename(output.absolute())
    return report


def _verify_run(job):
    run, entry, plan, config, variant, graph_mode = job
    audited = audit_run(run, graph_mode=graph_mode)
    require(entry == _entry(run, plan, config, variant, audited), "saved run manifest differs from the verified run")
    for key, location in EXPORTS.items():
        require(read_json(run / location) == audited[key], f"saved export differs from verification: {run.name}/{location}")
    return run, entry, audited


def verify_dataset(root: Path, *, graph_mode="verify", workers=1) -> dict:
    manifest = read_json(root / "dataset_manifest.json")
    require(manifest.get("schema_version") == DATASET_SCHEMA and manifest.get("synthetic") is True,
            "this reader requires a synthetic dataset manifest")
    config = Config.model_validate(manifest["config"])
    entries, stats, used_paths = manifest["runs"], _statistics(config), set()
    expected = [(structure(config, index), variant) for index in range(config.groups) for variant in config.variants]
    require(len(entries) == len(expected), "run count differs from the generation configuration")
    jobs = []
    for entry, (plan, variant) in zip(entries, expected, strict=True):
        name = entry["path"]
        require(Path(name).name == name and name == f"run_{entry['run_id']}" and name not in used_paths, "invalid or repeated run folder")
        used_paths.add(name)
        run = root / name
        require(run.resolve().is_relative_to(root.resolve()) and not run.is_symlink(), "run folder leaves its dataset")
        jobs.append((run, entry, plan, config, variant, graph_mode))
    for run, entry, audited in _jobs(_verify_run, jobs, workers):
        stats.observe(run, entry, audited)
    report = stats.report(entries)
    require(read_json(root / "statistics.json") == report and file_digest(root / "statistics.json") == manifest["statistics_sha256"],
            "saved statistics differ from verified results")
    return report
