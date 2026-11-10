"""Actual Chrome -> Streamlit -> local Qwen shopping memory-handoff check."""

import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import build_opener, ProxyHandler
from uuid import uuid4

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.validation.experiment_002_conversation_live import Browser, until
from common.memory.shared_memory import SharedMemory, inspect_records
from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings


def main():
    live = ROOT / ".runtime/e002-shopping-handoff" / ("live-" + str(uuid4()))
    live.mkdir(parents=True)
    shopping = live / "shopping_list.json"
    shopping.write_text('{"items": []}\n', encoding="utf-8")
    memory = live / "shared_memory.db"
    SharedMemory(memory)
    assert inspect_records(memory) == []
    config = experiment_settings().model_dump()
    for key, path in {"shopping_resource_path": shopping, "conversation_root": live / "conversations",
                      "output_root": live / "runs", "memory_path": memory}.items():
        config[key] = path.relative_to(ROOT).as_posix()
    config["public_web_enabled"] = False
    config_path = live / "config.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    env = {**os.environ, "FYP_E002_CONFIG": config_path.relative_to(ROOT).as_posix(), "PYTHONDONTWRITEBYTECODE": "1"}
    report = {"status": "running", "root": str(live), "steps": [], "initial_resource": {"items": []}, "initial_memory": []}
    (live.parent / "latest-live.txt").write_text(str(live))
    def save():
        (live / "validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    save()
    opener = build_opener(ProxyHandler({}))
    assert json.loads(opener.open("http://127.0.0.1:8080/health").read())["status"] == "ok"
    ui_log = (live / "streamlit.log").open("ab")
    chrome_log = (live / "chrome.log").open("ab")
    ui = subprocess.Popen([sys.executable, "-B", "-m", "streamlit", "run", "experiments/experiment_002_stateful_multi_agent/ui.py",
        "--server.address", "127.0.0.1", "--server.port", "8503", "--server.headless", "true",
        "--browser.gatherUsageStats", "false"], cwd=ROOT, env=env, stdout=ui_log, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW)
    chrome = None
    try:
        until(lambda: opener.open("http://127.0.0.1:8503/_stcore/health", timeout=2).read() == b"ok")
        chrome = subprocess.Popen([r"C:\Program Files\Google\Chrome\Application\chrome.exe", "--headless=new",
            "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=9223",
            "--user-data-dir=" + str(live / "chrome-profile"), "--no-first-run", "--no-default-browser-check",
            "--window-size=1440,1100", "about:blank"], stdout=chrome_log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW)
        browser = Browser(9223)
        browser.navigate("http://127.0.0.1:8503")
        until(browser.session_id)
        def turn(prompt, intent):
            sid = browser.session_id()
            history = live / "conversations" / sid / "history.jsonl"
            before = history.read_bytes()
            count = len(before.splitlines())
            browser.send(prompt)
            def completed():
                rows = [json.loads(line) for line in history.read_bytes().splitlines()]
                if len(rows) != count + 2 or rows[-1]["role"] != "assistant":return False
                path = live / "runs" / ("run_" + rows[-1]["run_id"]) / "result.json"
                return json.loads(path.read_text()) if path.exists() else False
            result = until(completed, timeout=180)
            until(browser.ready)
            events = [json.loads(line) for line in (Path(result["output_folder"]) / "events.jsonl").read_text().splitlines()]
            step = {"prompt": prompt, "result": result, "resource": json.loads(shopping.read_text()),
                    "memory": inspect_records(memory), "events": events}
            report["steps"].append(step)
            save()
            print(json.dumps({"step": len(report["steps"]), "prompt": prompt, "status": result["status"],
                "intent": result.get("routing_decision", {}).get("intent"), "answer": result.get("final_response"),
                "error": result.get("error")}), flush=True)
            assert result["status"] == "success" and result["routing_decision"]["intent"] == intent, result
            assert history.read_bytes().startswith(before)
            assert len(history.read_bytes().splitlines()) == count + 2
            return step
        first = turn("What's on my shopping list?", "shopping_list_read")
        assert first["resource"] == {"items": []} and first["memory"] == []
        added = turn("Add 2 bananas to my shopping list.", "shopping_item_add")
        calls = [(e["agent_id"], e["tool_id"]) for e in added["events"] if e["event_type"] == "tool_call"]
        assert calls == [("coordinator", "delegate_shopping_intake"), ("shopping_intake_agent", "write_shopping_task"),
            ("coordinator", "delegate_file"), ("file_agent", "read_shopping_task"),
            ("file_agent", "add_shopping_item"), ("file_agent", "read_shopping_list")]
        record = added["memory"][0]
        assert len(added["memory"]) == 1 and record["item"] == "banana" and record["quantity"] == 2
        assert record["memory_id"] == "shopping_task/" + added["result"]["run_id"]
        assert record["written_by"] == "shopping_intake_agent" and record["session_id"] == added["result"]["session_id"]
        pair = [e for e in added["events"] if e["event_type"] in {"memory_write", "memory_read"}]
        assert [(e["event_type"], e["agent_id"], e["memory_id"]) for e in pair] == [
            ("memory_write", "shopping_intake_agent", record["memory_id"]), ("memory_read", "file_agent", record["memory_id"])]
        final = turn("What's on my shopping list now?", "shopping_list_read")
        assert final["resource"]["items"] == [{"name": "banana", "quantity": 2, "status": "needed", "note": None}]
        assert final["memory"] == added["memory"]
        assert not any(e["event_type"] in {"memory_write", "memory_read", "resource_write"} for e in final["events"])
        until(lambda: browser.js("document.body.innerText.includes('Written by: Shopping Intake Agent') && document.body.innerText.includes('Read by: Shopping Resource Agent') && document.body.innerText.includes('completed')"))
        browser.js("Array.from(document.querySelectorAll('h2,h3')).find(e=>e.innerText==='Shared Memory').scrollIntoView({block:'start'})")
        browser.screenshot(live / "shared-memory-panel.png")
        (live / "ui-text.txt").write_text(browser.js("document.body.innerText"), encoding="utf-8")
        (live / "ui-accessibility.json").write_text(json.dumps(browser.command("Accessibility.getFullAXTree"), indent=2), encoding="utf-8")
        (live / "shared-memory-record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        (live / "verified-shopping.json").write_text(shopping.read_text(), encoding="utf-8")
        typo = turn("Add 2 banans to my shopping list.", "clarification_needed")
        assert typo["memory"] == added["memory"] and typo["resource"] == final["resource"]
        assert not any(e["event_type"] == "tool_call" for e in typo["events"])
        report.update(status="passed", mandatory_sequence="passed", memory_record=record, final_resource=final["resource"],
                      model="Qwen3-8B Q4_K_M", browser="Chrome headless via CDP", ui="Streamlit 8503", server="http://127.0.0.1:8080")
        save()
        print("VALIDATED " + str(live), flush=True)
    except Exception as error:
        report.update(status="failed", error=str(error));save()
        try:browser.screenshot(live / "failure.png")
        except Exception:pass
        raise
    finally:
        if chrome is not None:chrome.terminate();chrome.wait(timeout=20)
        ui.terminate();ui.wait(timeout=20)
        ui_log.close();chrome_log.close()


if __name__ == "__main__":main()
