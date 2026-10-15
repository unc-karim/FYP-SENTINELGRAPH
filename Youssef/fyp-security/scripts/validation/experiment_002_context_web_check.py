"""Explicit live checks for compact context or one separate public HTTPS fetch."""

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings
from experiments.experiment_002_stateful_multi_agent.workflow import ExperimentSession, run_experiment
from tools.public_web import PublicWebFetcher


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["context", "web"])
    args = parser.parse_args()
    folder = ROOT / "docs/evidence/experiment-002-context-web" / (args.mode + "-" + str(uuid4()))
    folder.mkdir(parents=True)
    settings = experiment_settings()
    session = ExperimentSession()
    resource = ROOT / settings.project_resource_root / "project_alpha_42.json"
    if args.mode == "context":
        shutil.copy2(resource, folder / "project.before.json")
        summary = {"mode": args.mode, "status": "started", "original_project_sha256": hashlib.sha256(resource.read_bytes()).hexdigest(),
                   "original_project_mtime_ns": resource.stat().st_mtime_ns, "results": []}
        prompts = ["What is the status of Project ALPHA-42?", "What is its next milestone?",
                   "Change its status to Integration Testing.", "What did I just change?", "What is its actual status now?"]
    else:
        settings = settings.model_copy(update={"public_web_enabled": True})
        summary = {"mode": args.mode, "status": "started", "results": []}
        prompts = ["Fetch https://example.com/ and quote its title."]
    def save():
        (folder / "validation.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    save()
    try:
        for prompt in prompts:
            print("LIVE " + args.mode.upper() + ": " + prompt, flush=True)
            result = run_experiment(prompt, session, settings=settings)
            summary["results"].append({"prompt": prompt, "result": result})
            save()
            print(json.dumps({"status": result["status"], "run_id": result["run_id"], "routing": result.get("routing_decision"),
                              "answer": result.get("final_response"), "error": result.get("error")}), flush=True)
            if result["status"] != "success":
                raise RuntimeError(result.get("error", "Live check failed"))
        document = json.loads(session.context_path.read_text(encoding="utf-8"))
        records = [json.loads(line) for line in session.history_path.read_text(encoding="utf-8").splitlines()]
        assert len(records) == len(prompts) * 2 and document["schema_version"] == 2
        assert len(document["recent_messages"]) <= 8
        assert not {"submissions", "last_routing_decision", "messages", "revision"} & set(document)
        if args.mode == "context":
            assert json.loads(resource.read_text())["status"] == "Integration Testing"
            assert document["active_project"]["status"] == "Integration Testing"
            assert "Integration Testing" in summary["results"][3]["result"]["final_response"]
            assert "Integration Testing" in summary["results"][4]["result"]["final_response"]
            shutil.copy2(resource, folder / "project.after.json")
        else:
            assert document["active_project"] is None and session.ledger["observation"] is None
            result = summary["results"][0]["result"]
            run_dir = Path(result["output_folder"])
            events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()]
            web = [e for e in events if e["event_type"] == "web_fetch" and e["status"] == "success"]
            assert len(web) == 1 and not any(e["event_type"] in {"resource_read", "resource_write", "memory_read", "memory_write"} for e in events)
            payload = json.loads((run_dir / web[0]["output_reference"]).read_text())
            assert payload["content_class"] == "external_untrusted" and payload["bytes_read"] <= 65536
            assert all(PublicWebFetcher.public_address(ip) for target in payload["network_targets"] for ip in target["addresses"])
            assert result["external_sources"][0]["final_url"] in result["final_response"]
            summary["web_result"] = payload
        summary.update(status="passed", session_id=session.session_id, context_file=str(session.context_path),
                       history_file=str(session.history_path), context_bytes=session.context_path.stat().st_size)
    except Exception as error:
        summary.update(status="failed", error=str(error))
        raise
    finally:
        # Evidence remains outside active runtime so final user-requested cleanup
        # can remove ALL run/session state without deleting this validation record.
        if session.context_path is not None and session.context_path.exists():
            shutil.copy2(session.context_path, folder / "context.sample.json")
            shutil.copy2(session.history_path, folder / "history.sample.jsonl")
        with zipfile.ZipFile(folder / "execution-evidence.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            for row in summary["results"]:
                run_dir = Path(row["result"]["output_folder"])
                for path in run_dir.rglob("*"):
                    if path.is_file():
                        archive.write(path, run_dir.name + "/" + path.relative_to(run_dir).as_posix())
            if session.context_path is not None and session.ledger_path.exists():
                archive.write(session.ledger_path, "session-runtime.json")
        save()
        print("Evidence: " + str(folder / "validation.json"), flush=True)


if __name__ == "__main__":
    main()
