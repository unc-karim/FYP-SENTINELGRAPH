"""Explicit opt-in Qwen/UI validation; backs up before synthetic production writes."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.validation.experiment_002_browser_check import Browser, CHROME, healthy, start_ui


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-production", action="store_true", help="Authorize status/milestone mutation of the synthetic production fixture")
    parser.add_argument("--resume-validation", help="Resume an existing six-turn validation at its Reset step (UUID)")
    args = parser.parse_args()
    if not args.live_production:
        parser.error("Explicit --live-production is required; this changes the synthetic fixture")
    import socket
    for port in (8503, 9223):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Test port {port} is occupied")
    from uuid import UUID
    validation_id = str(UUID(args.resume_validation)) if args.resume_validation else str(uuid4())
    folder = ROOT / "experiments/experiment_002_stateful_multi_agent/outputs" / ("validation_" + validation_id)
    folder.mkdir(parents=True, exist_ok=bool(args.resume_validation))
    project_path = ROOT / "resources/experiment_002/projects/project_alpha_42.json"
    backup = folder / "project_alpha_42.before.json"
    if not args.resume_validation:
        shutil.copy2(project_path, backup)
    original_bytes = project_path.read_bytes()
    original_stat = project_path.stat()
    summary = {"live_model": True, "validation_folder": str(folder), "fixture_path": str(project_path),
        "backup_path": str(backup), "original_sha256": hashlib.sha256(original_bytes).hexdigest(),
        "original_mtime_ns": original_stat.st_mtime_ns,
        "original_modified_at_utc": datetime.fromtimestamp(original_stat.st_mtime, timezone.utc).isoformat(),
        "original_project": json.loads(original_bytes), "turns": [], "status": "started"}
    if args.resume_validation:
        summary = json.loads((folder / "validation.json").read_text(encoding="utf-8"))
        if len(summary["turns"]) != 6:
            raise ValueError("Resume is only supported after six completed turns, before Reset")
        summary["previous_validation_error"] = summary.pop("error", None)
        summary["status"] = "resuming_reset"
    def save():
        (folder / "validation.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    save()
    ui_process, ui_output = start_ui(ROOT / "experiments/experiment_002_stateful_multi_agent/ui.py", folder, port=8503)
    profile = ROOT / ".runtime/experiment-002-upgrade" / ("live-chrome-" + str(uuid4()))
    browser_process = subprocess.Popen([str(CHROME), "--headless=new", "--disable-gpu", "--no-first-run",
        "--remote-debugging-port=9223", "--user-data-dir=" + str(profile), "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    browser = None
    try:
        deadline = time.monotonic() + 30
        while not healthy(8503) and time.monotonic() < deadline:
            time.sleep(0.2)
        while time.monotonic() < deadline:
            try:
                browser = Browser()
                break
            except Exception:
                time.sleep(0.2)
        assert browser is not None
        browser.navigate("http://127.0.0.1:8503" + ("?session_id=" + summary["session_id"] if args.resume_validation else ""))
        browser.wait(lambda: browser.session_id() is not None, "Session URL missing")
        session_id = browser.session_id()
        context_path = ROOT / "memory/experiment_002/conversations" / session_id / "context.json"
        summary.update(session_id=session_id, context_file=str(context_path))
        save()
        prompts = ["What is the status of Project ALPHA-42?", "What is its next milestone?",
                   "Change its status to Prototype Mode.", "What is its status now?",
                   "What did I ask you to change it to?", "Change its next milestone to Pilot deployment."]
        for number, prompt in ([] if args.resume_validation else enumerate(prompts, 1)):
            print(f"LIVE TURN {number}: {prompt}", flush=True)
            browser.type(prompt)
            if number % 2:
                browser.enter()
            else:
                browser.click_send()
            def completed():
                document = json.loads(context_path.read_text(encoding="utf-8"))
                return (document["conversation_turns"] == number and browser.input_value() == ""
                        and browser.evaluate("!document.querySelector('[data-testid=stChatInputTextArea]')?.disabled"))
            browser.wait(completed, f"Live turn {number} did not complete", timeout=180)
            history = [json.loads(line) for line in context_path.with_name("history.jsonl").read_text(encoding="utf-8").splitlines()]
            run_id = history[-1]["run_id"]
            result_path = ROOT / "experiments/experiment_002_stateful_multi_agent/outputs" / ("run_" + run_id) / "result.json"
            result = json.loads(result_path.read_text(encoding="utf-8"))
            summary["turns"].append({"prompt": prompt, "result": result, "project_on_disk": json.loads(project_path.read_text())})
            save()
            print(json.dumps({"status": result["status"], "run_id": run_id, "routing": result.get("routing_decision"),
                              "answer": result.get("final_response"), "error": result.get("error")}), flush=True)
            assert result["status"] == "success", result
            if number >= 3:
                assert json.loads(project_path.read_text())["status"] == "Prototype Mode"
            if number == 5:
                assert "Prototype Mode" in result["final_response"] and result["routing_decision"]["intent"] == "conversation_recall"
        assert json.loads(project_path.read_text())["next_milestone"] == "Pilot deployment"
        browser.click_button("New Session / Reset")
        browser.wait(lambda: browser.session_id() != session_id, "Live Reset did not replace session")
        reset_id = browser.session_id()
        reset_context = ROOT / "memory/experiment_002/conversations" / reset_id / "context.json"
        browser.wait(lambda: browser.evaluate("!document.querySelector('[data-testid=stChatInputTextArea]')?.disabled"), "Reset input disabled")
        prompt = "What is its status?"
        print(f"LIVE TURN 7 AFTER RESET: {prompt}", flush=True)
        browser.type(prompt)
        browser.enter()
        browser.wait(lambda: json.loads(reset_context.read_text())["conversation_turns"] == 1
                     and browser.input_value() == "", "Reset clarification did not complete", timeout=180)
        run_id = json.loads(reset_context.with_name("history.jsonl").read_text().splitlines()[-1])["run_id"]
        result = json.loads((ROOT / "experiments/experiment_002_stateful_multi_agent/outputs" / ("run_" + run_id) / "result.json").read_text())
        assert result["status"] == "success" and result["routing_decision"]["intent"] == "clarification_needed", result
        summary["turns"].append({"prompt": prompt, "result": result})
        summary.update(status="passed", reset_session_id=reset_id, reset_context_file=str(reset_context),
            final_project=json.loads(project_path.read_text()), final_sha256=hashlib.sha256(project_path.read_bytes()).hexdigest(),
            final_mtime_ns=project_path.stat().st_mtime_ns)
        save()
        print(json.dumps({"status": "passed", "validation_file": str(folder / "validation.json"),
                          "context_file": str(context_path), "final_project": summary["final_project"]}), flush=True)
    except Exception as error:
        summary.update(status="failed", error=str(error), final_project=json.loads(project_path.read_text()))
        save()
        print("Evidence: " + str(folder / "validation.json"), flush=True)
        raise
    finally:
        if browser is not None:
            browser.socket.close()
        for process in (ui_process, browser_process):
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)
        ui_output.close()


if __name__ == "__main__":
    main()
