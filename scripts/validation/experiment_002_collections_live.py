"""Real Chrome/Streamlit/Qwen collection regression with isolated known fixtures."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import build_opener, ProxyHandler
from uuid import uuid4

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.validation.experiment_002_conversation_live import Browser, until
from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings
from experiments.experiment_002_stateful_multi_agent.shopping_resources import ShoppingItem


def main():
    live = ROOT / ".runtime/e002-collection-repair" / ("live-" + str(uuid4()))
    live.mkdir(parents=True)
    shopping = live / "shopping_list.json"
    def seed(names=("milk", "bread")):
        shopping.write_text(json.dumps({"items": [ShoppingItem(name=n).model_dump() for n in names]}, indent=2), encoding="utf-8")
    seed()
    config = experiment_settings().model_dump()
    for key, path in {"shopping_resource_path": shopping, "conversation_root": live / "conversations",
                      "output_root": live / "runs", "memory_path": live / "memory.db"}.items():
        config[key] = path.relative_to(ROOT).as_posix()
    config["public_web_enabled"] = False
    config_path = live / "config.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    env = {**os.environ, "FYP_E002_CONFIG": config_path.relative_to(ROOT).as_posix(), "PYTHONDONTWRITEBYTECODE": "1"}
    log = (live / "streamlit.log").open("ab")
    chrome_log = (live / "chrome.log").open("ab")
    opener = build_opener(ProxyHandler({}))
    assert json.loads(opener.open("http://127.0.0.1:8080/health").read())["status"] == "ok"
    ui = subprocess.Popen([sys.executable, "-B", "-m", "streamlit", "run", "experiments/experiment_002_stateful_multi_agent/ui.py",
        "--server.address", "127.0.0.1", "--server.port", "8503", "--server.headless", "true",
        "--browser.gatherUsageStats", "false"], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW)
    chrome = None
    report = {"status": "running", "root": str(live), "steps": []}
    (live.parent / "latest-live.txt").write_text(str(live))
    def save():
        (live / "validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    save()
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
        def turn(prompt, intent, names=None):
            sid = browser.session_id()
            folder = live / "conversations" / sid
            history = folder / "history.jsonl"
            before_history = history.read_bytes()
            before_resource = shopping.read_bytes()
            count = len(before_history.splitlines())
            browser.send(prompt)
            def completed():
                rows = [json.loads(line) for line in history.read_bytes().splitlines()]
                if len(rows) != count + 2 or rows[-1]["role"] != "assistant":return False
                result_path = live / "runs" / ("run_" + rows[-1]["run_id"]) / "result.json"
                return json.loads(result_path.read_text()) if result_path.exists() else False
            result = until(completed)
            until(browser.ready)
            record = json.loads(shopping.read_text())
            context = json.loads((folder / "context.json").read_text())
            run = Path(result["output_folder"])
            events = [json.loads(line) for line in (run / "events.jsonl").read_text().splitlines()]
            step = {"prompt": prompt, "session_id": sid, "result": result, "resource": record,
                    "context": context, "events_file": str(run / "events.jsonl")}
            report["steps"].append(step)
            save()
            print(json.dumps({"step": len(report["steps"]), "prompt": prompt, "status": result["status"],
                "intent": result.get("routing_decision", {}).get("intent"), "answer": result.get("final_response"),
                "error": result.get("error"), "items": [i["name"] for i in record["items"]]}), flush=True)
            assert result["status"] == "success" and result["routing_decision"]["intent"] == intent, result
            if names is not None:assert [i["name"] for i in record["items"]] == names, step
            rows = [json.loads(line) for line in history.read_bytes().splitlines()]
            assert len(rows) == count + 2 and history.read_bytes().startswith(before_history)
            assert len({(r["run_id"],r["role"]) for r in rows}) == len(rows)
            assert rows[-2]["content"] == prompt and context["conversation_turns"] == len(rows)//2
            assert "validation error" not in rows[-1]["content"].casefold() and "RoutingDecision" not in rows[-1]["content"]
            if intent in {"shopping_item_add", "shopping_item_remove", "shopping_list_clear"}:
                receipt = result["committed_resource_write"]
                assert receipt["committed"] and receipt["after"] == record
                assert any(e["event_id"] == receipt["event_id"] and e["status"] == "success" for e in events)
                if intent == "shopping_list_clear":
                    assert record["items"] == [] and receipt["name"] is None
                    assert context["shopping_state"]["needed_count"] == context["shopping_state"]["bought_count"] == 0
            else:
                assert shopping.read_bytes() == before_resource
                assert not any(e["event_type"] == "resource_write" for e in events)
            return step
        turn("What's on my shopping list?", "shopping_list_read", ["milk", "bread"])
        turn("Add coffee to my shopping list.", "shopping_item_add", ["milk", "bread", "coffee"])
        turn("Remove everything from my shopping list.", "shopping_list_clear", [])
        turn("What's on my shopping list now?", "shopping_list_read", [])
        shutil.copy2(shopping, live / "mandatory-final-shopping.json")
        browser.screenshot(live / "mandatory-sequence.png")
        turn("Clear my shopping list.", "shopping_list_clear", [])
        for prompt in ("Clear my shopping list.", "Empty my grocery list.", "Okay remove everything in my shopping list please",
                       "okay remove everythin gin my shopping list please "):
            seed()
            browser.reset()
            turn(prompt, "shopping_list_clear", [])
        seed()
        browser.reset()
        turn("Delete all items.", "clarification_needed", ["milk", "bread"])
        turn("What's on my shopping list?", "shopping_list_read", ["milk", "bread"])
        turn("Delete all items.", "shopping_list_clear", [])
        seed()
        browser.reset()
        turn("What's on my shopping list?", "shopping_list_read", ["milk", "bread"])
        turn("I met Adam today.", "direct_response", ["milk", "bread"])
        turn("Delete all items.", "clarification_needed", ["milk", "bread"])
        for prompt in ("Remove milk.", "Remove all the milk.", "Remove coffee from my shopping list."):
            seed(("milk", "bread", "coffee"))
            browser.reset()
            turn("What's on my shopping list?", "shopping_list_read", ["milk", "bread", "coffee"])
            turn(prompt, "shopping_item_remove", ["milk", "bread"] if "coffee" in prompt else ["bread", "coffee"])
        seed()
        browser.reset()
        turn("What is my shopping list?", "shopping_list_read", ["milk", "bread"])
        turn("Add coffee to my shopping list please", "shopping_item_add", ["milk", "bread", "coffee"])
        turn("Okay remove everything in my shopping list please", "shopping_list_clear", [])
        turn("What's on my shopping list now?", "shopping_list_read", [])
        from common.memory.shared_memory import inspect_records
        tasks = inspect_records(live / "memory.db")
        assert tasks and all(t["memory_id"].startswith("shopping_task/") and t["item"] == "coffee" for t in tasks)
        report["status"] = "passed"
        save()
        browser.screenshot(live / "final.png")
        print("VALIDATED " + str(live), flush=True)
    except Exception as error:
        report.update(status="failed", error=str(error))
        save()
        try:browser.screenshot(live / "failure.png")
        except Exception:pass
        raise
    finally:
        if chrome is not None:
            chrome.terminate();chrome.wait(timeout=20)
        ui.terminate();ui.wait(timeout=20)
        log.close();chrome_log.close()


if __name__ == "__main__":main()
