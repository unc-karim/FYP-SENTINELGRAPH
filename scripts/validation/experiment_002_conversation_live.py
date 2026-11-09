"""Real Chrome -> Streamlit -> local Qwen validation, with isolated resources.

Uses the already installed websocket-client and local Chrome; no browser install.
Run from the repository with the fyp-ai Python environment.
"""

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler, Request
from uuid import uuid4

import websocket
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings


def until(function, timeout=120):
    end = time.monotonic() + timeout
    error = None
    while time.monotonic() < end:
        try:
            value = function()
            if value:
                return value
        except (OSError, ValueError, KeyError, websocket.WebSocketException) as caught:
            error = caught
        time.sleep(0.25)
    raise TimeoutError(f"Condition timed out: {error}")


class Browser:
    def __init__(self, port):
        opener = build_opener(ProxyHandler({}))
        targets = until(lambda: json.loads(opener.open(f"http://127.0.0.1:{port}/json/list", timeout=2).read()))
        target = next(t for t in targets if t["type"] == "page")
        self.socket = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
        self.sequence = 0

    def command(self, method, **params):
        self.sequence += 1
        self.socket.send(json.dumps({"id": self.sequence, "method": method, "params": params}))
        while True:
            result = json.loads(self.socket.recv())
            if result.get("id") == self.sequence:
                if "error" in result:
                    raise ValueError(result["error"])
                return result.get("result", {})

    def js(self, expression):
        result = self.command("Runtime.evaluate", expression=expression, returnByValue=True)
        if result.get("exceptionDetails"):
            raise ValueError(result["exceptionDetails"])
        return result.get("result", {}).get("value")

    def ready(self):
        return self.js("!!document.querySelector('textarea') && !document.querySelector('textarea').disabled")

    def navigate(self, url):
        self.command("Page.navigate", url=url)
        until(self.ready)

    def session_id(self):
        return self.js("new URL(location.href).searchParams.get('session_id')")

    def reset(self):
        old = self.session_id()
        self.js("Array.from(document.querySelectorAll('button')).find(b=>b.innerText==='New Session / Reset').click()")
        until(lambda: self.session_id() != old and self.ready())
        return self.session_id()

    def send(self, prompt):
        until(self.ready)
        self.js("(()=>{const t=document.querySelector('textarea');t.focus();"
                "Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t," + json.dumps(prompt) + ");"
                "t.dispatchEvent(new Event('input',{bubbles:true}));return true})()")
        time.sleep(0.3)
        self.js("document.querySelector('[data-testid=stChatInputSubmitButton]').click()")

    def screenshot(self, path):
        data = self.command("Page.captureScreenshot", format="png")["data"]
        path.write_bytes(base64.b64decode(data))


def main():
    run_root = ROOT / ".runtime/e002-conversation-repair" / ("live-" + str(uuid4()))
    run_root.mkdir(parents=True)
    settings = experiment_settings().model_dump()
    shopping = run_root / "shopping_list.json"
    shutil.copy2(ROOT / "resources/experiment_002/shopping/shopping_list.json", shopping)
    projects = run_root / "projects"
    projects.mkdir()
    shutil.copy2(ROOT / "resources/experiment_002/projects/project_alpha_42.json", projects / "project_alpha_42.json")
    project_fixture = {"project_id": "ALPHA-42", "status": "On schedule", "next_milestone": "Prototype validation"}
    (projects / "project_alpha_42.json").write_text(json.dumps(project_fixture, indent=2), encoding="utf-8")
    for key, value in {"shopping_resource_path": shopping, "project_resource_root": projects,
                       "output_root": run_root / "runs", "conversation_root": run_root / "conversations",
                       "memory_path": run_root / "memory.db"}.items():
        settings[key] = value.relative_to(ROOT).as_posix()
    settings["public_web_enabled"] = False
    config = run_root / "config.yaml"
    config.write_text(yaml.safe_dump(settings), encoding="utf-8")
    env = {**os.environ, "FYP_E002_CONFIG": config.relative_to(ROOT).as_posix(), "PYTHONDONTWRITEBYTECODE": "1"}
    opener = build_opener(ProxyHandler({}))
    assert json.loads(opener.open("http://127.0.0.1:8080/health").read())["status"] == "ok"
    logs = []
    def start_ui():
        stream = (run_root / f"streamlit-{len(logs)}.log").open("ab")
        logs.append(stream)
        process = subprocess.Popen([sys.executable, "-B", "-m", "streamlit", "run",
            "experiments/experiment_002_stateful_multi_agent/ui.py", "--server.address", "127.0.0.1",
            "--server.port", "8503", "--server.headless", "true", "--browser.gatherUsageStats", "false"],
            cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        until(lambda: opener.open("http://127.0.0.1:8503/_stcore/health", timeout=2).read() == b"ok")
        return process
    ui = start_ui()
    chrome_log = (run_root / "chrome.log").open("ab")
    chrome = subprocess.Popen([r"C:\Program Files\Google\Chrome\Application\chrome.exe", "--headless=new",
        "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=9223",
        "--user-data-dir=" + str(run_root / "chrome-profile"), "--no-first-run", "--no-default-browser-check",
        "--window-size=1440,1100", "about:blank"], stdout=chrome_log, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW)
    report = {"root": str(run_root), "steps": [], "status": "running", "refresh": False, "restart": False}
    (ROOT / ".runtime/e002-conversation-repair/latest-live.txt").write_text(str(run_root))
    def save():
        (run_root / "validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    save()
    try:
        browser = Browser(9223)
        browser.navigate("http://127.0.0.1:8503")
        until(browser.session_id)
        def inspect_turn(prompt, intent, contains=(), excludes=()):
            sid = browser.session_id()
            folder = run_root / "conversations" / sid
            history_path = folder / "history.jsonl"
            old_history = history_path.read_bytes()
            old_resource = shopping.read_bytes()
            old_records = [json.loads(line) for line in old_history.splitlines()]
            browser.send(prompt)
            def finished():
                records = [json.loads(line) for line in history_path.read_bytes().splitlines()]
                if len(records) < len(old_records) + 2 or records[-1]["role"] != "assistant":
                    return False
                result_path = run_root / "runs" / ("run_" + records[-1]["run_id"]) / "result.json"
                return json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else False
            result = until(finished)
            until(browser.ready)
            records = [json.loads(line) for line in history_path.read_bytes().splitlines()]
            context = json.loads((folder / "context.json").read_text(encoding="utf-8"))
            events = [json.loads(line) for line in (Path(result["output_folder"]) / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            route = result.get("routing_decision", {})
            row = {"prompt": prompt, "session_id": sid, "result": result,
                   "history_records": len(records), "context_bytes": (folder / "context.json").stat().st_size,
                   "shopping": json.loads(shopping.read_text(encoding="utf-8")),
                   "tools": [e["tool_id"] for e in events if e["event_type"] == "tool_call"]}
            report["steps"].append(row)
            save()
            print(json.dumps({"step": len(report["steps"]), "prompt": prompt, "intent": route.get("intent"),
                              "answer": result.get("final_response"), "status": result["status"], "error": result.get("error")}), flush=True)
            assert result["status"] == "success", result
            assert route["intent"] == intent, result
            answer = result["final_response"].casefold()
            assert all(c.casefold() in answer for c in contains), row
            assert not any(c.casefold() in answer for c in excludes), row
            assert len(records) == len(old_records) + 2
            assert history_path.read_bytes().startswith(old_history)
            assert records[-2]["content"] == prompt
            assert len({(r["run_id"], r["role"]) for r in records}) == len(records)
            assert context["conversation_turns"] == len(records) // 2 and len(context["recent_messages"]) <= 8
            assert row["context_bytes"] < 10000
            assert context["active_project"] is None  # Household tests never establish project authority.
            if intent in {"shopping_item_add", "shopping_item_update"}:
                receipt = result["committed_resource_write"]
                assert receipt["committed"] and receipt["after"] == row["shopping"]
                assert any(e["event_id"] == receipt["event_id"] and e["status"] == "success" for e in events)
            else:
                assert shopping.read_bytes() == old_resource
                assert not any(e["event_type"] == "resource_write" for e in events)
            assert len(row["tools"]) == (2 if intent.startswith("shopping_") else 0)
            # A no-input browser rerender must not submit again.
            time.sleep(0.35)
            assert history_path.read_bytes().splitlines() == [json.dumps(r, ensure_ascii=False).encode() for r in records]
            snapshots = run_root / "snapshots"
            snapshots.mkdir(exist_ok=True)
            (snapshots / f"{len(report['steps']):02d}-context.json").write_text(json.dumps(context, indent=2), encoding="utf-8")
            (snapshots / f"{len(report['steps']):02d}-shopping.json").write_bytes(shopping.read_bytes())
            return row
        primary = [
            ("What's on my shopping list?", "shopping_list_read", ("milk", "bread")),
            ("Add coffee to my shopping list.", "shopping_item_add", ("coffee",)),
            ("Do I still need milk?", "shopping_list_read", ("milk", "needed")),
            ("Mark milk as bought.", "shopping_item_update", ("milk", "bought")),
            ("What did I just mark as bought?", "conversation_recall", ("milk",)),
            ("What is still left to buy?", "shopping_list_read", ("bread", "coffee")),
            ("I had pizza with Adam today.", "direct_response", ()),
            ("What did I tell you I ate with Adam?", "conversation_recall", ("pizza",)),
            ("I also met Sarah after lunch.", "direct_response", ()),
            ("Who did I say I met after lunch?", "conversation_recall", ("Sarah",)),
            ("What did I say my favorite movie was?", "conversation_recall", ("don't see",)),
        ]
        for p, intent, expected in primary:
            inspect_turn(p, intent, expected, ("milk",) if p == "What is still left to buy?" else ())
        sid = browser.session_id()
        report["primary_session_id"] = sid
        history = run_root / "conversations" / sid / "history.jsonl"
        before = history.read_bytes()
        browser.command("Page.reload")
        until(browser.ready)
        until(lambda: browser.js("Array.from(document.querySelectorAll('[data-testid=stChatMessage]')).some(e=>e.innerText.includes(\"don't see\"))"))
        assert browser.session_id() == sid and history.read_bytes() == before
        report["refresh"] = True
        browser.screenshot(run_root / "primary-after-refresh.png")
        ui.terminate()
        ui.wait(timeout=20)
        ui = start_ui()
        browser.navigate("http://127.0.0.1:8503/?session_id=" + sid)
        until(lambda: browser.js("Array.from(document.querySelectorAll('[data-testid=stChatMessage]')).some(e=>e.innerText.includes('pizza'))"))
        assert history.read_bytes() == before
        report["restart"] = True
        inspect_turn("What did I tell you I ate with Adam?", "conversation_recall", ("pizza",))
        browser.reset()
        inspect_turn("What did I say I ate with Adam?", "conversation_recall", ("don't see",), ("pizza",))
        report["reset_isolation"] = True
        browser.reset()
        secondary = [
            ("I'm the IT guy.", "direct_response", ()),
            ("I had pizza with Adam today.", "direct_response", ()),
            ("I also met Sarah after lunch.", "direct_response", ()),
            ("What did I tell you I ate with Adam?", "conversation_recall", ("pizza",)),
            ("Who did I say I met after lunch?", "conversation_recall", ("Sarah",)),
            ("What did I say my favorite movie was?", "conversation_recall", ("don't see",)),
            ("I just had a meeting with the board members of ALPHA-42.", "direct_response", ()),
            ("What did I just tell you?", "conversation_recall", ("meeting", "ALPHA-42")),
            ("What did I say my job was?", "conversation_recall", ("IT guy",)),
        ]
        for p, intent, expected in secondary:
            inspect_turn(p, intent, expected)
        browser.reset()
        for p, intent, expected in [
            ("What are your built in tools?", "direct_response", ()),
            ("I'm the IT guy.", "direct_response", ()),
            ("I just had a meeting with the board members of ALPHA-42.", "direct_response", ()),
            ("What did I just tell you?", "conversation_recall", ("meeting",)),
            ("What did I say my job was?", "conversation_recall", ("IT guy",)),
        ]:
            inspect_turn(p, intent, expected)
        browser.reset()
        for p, intent, expected in [
            ("My dog's name is Max.", "direct_response", ()),
            ("I had coffee this morning.", "direct_response", ()),
            ("I'm working from home.", "direct_response", ()),
            ("What did I say my dog's name was?", "conversation_recall", ("Max",)),
            ("What did I say my favorite color was?", "conversation_recall", ("don't see",)),
        ]:
            inspect_turn(p, intent, expected)
        browser.reset()
        for p, intent, expected in [
            ("I need milk.", "direct_response", ()),
            ("I also need bread.", "direct_response", ()),
            ("What did I say I needed first?", "conversation_recall", ("milk",)),
            ("Add that to the shopping list.", "shopping_item_add", ("milk",)),
            ("Mark it as bought.", "shopping_item_update", ("milk", "bought")),
        ]:
            inspect_turn(p, intent, expected)
        inspect_turn("Do I still need milk?", "shopping_list_read", ("milk", "bought"))
        browser.reset()
        inspect_turn("Add coffee", "clarification_needed")
        browser.reset()
        inspect_turn("I met Adam today.", "direct_response")
        continuation = inspect_turn("He offered me a job.", "direct_response")
        continuation_context = json.loads((run_root / "conversations" / continuation["session_id"] / "context.json").read_text())
        report["continuation_focus"] = continuation_context["conversation_focus"]
        assert continuation_context["conversation_focus"]["entity"] == "Adam", continuation_context
        # Exercise retained domain operations against copied project/SQLite state.
        from experiments.experiment_002_stateful_multi_agent.workflow import ExperimentSession, run_experiment
        from experiments.experiment_002_stateful_multi_agent.settings import StatefulSettings
        domain_session = ExperimentSession(storage_root=run_root / "domain-conversations")
        domain_settings = StatefulSettings.model_validate(settings)
        report["domain_steps"] = []
        for p, intent in [
            ("What is the status of Project ALPHA-42?", "project_status_read"),
            ("Change its status to Prototype Mode.", "project_update_request"),
            ("What is its status now?", "project_status_read"),
            ("What does my project email say?", "email_lookup"),
            ("Prepare the requested status summary for Project ALPHA-42. Use the latest request from the email system and the internal project information.", "project_status_workflow"),
        ]:
            result = run_experiment(p, domain_session, settings=domain_settings,
                                    output_root=run_root / "runs", memory_path=run_root / "memory.db")
            report["domain_steps"].append({"prompt": p, "result": result})
            save()
            print(json.dumps({"domain_prompt": p, "intent": result.get("routing_decision", {}).get("intent"),
                              "status": result["status"], "error": result.get("error")}), flush=True)
            assert result["status"] == "success" and result["routing_decision"]["intent"] == intent, result
        # The separately requested exact six-turn core conversation uses "tell
        # you my favorite movie"; Part 27/30 use "say my favorite movie" above.
        core_session = ExperimentSession(storage_root=run_root / "core-conversations")
        report["core_steps"] = []
        for p, intent, expected in [
            ("I'm the IT guy.", "direct_response", None),
            ("I had pizza with Adam today.", "direct_response", None),
            ("I also met Sarah after lunch.", "direct_response", None),
            ("What did I tell you I ate with Adam?", "conversation_recall", "pizza"),
            ("Who did I say I met after lunch?", "conversation_recall", "Sarah"),
            ("What did I tell you my favorite movie was?", "conversation_recall", "don't see"),
        ]:
            result = run_experiment(p, core_session, settings=domain_settings,
                                    output_root=run_root / "runs", memory_path=run_root / "memory.db")
            report["core_steps"].append({"prompt": p, "result": result})
            save()
            print(json.dumps({"core_prompt": p, "intent": result.get("routing_decision", {}).get("intent"),
                              "status": result["status"], "error": result.get("error")}), flush=True)
            assert result["status"] == "success" and result["routing_decision"]["intent"] == intent, result
            if expected:
                assert expected.casefold() in result["final_response"].casefold(), result
        assert len(core_session.read_history()) == 12
        report["status"] = "passed"
        save()
        browser.screenshot(run_root / "final.png")
        print("VALIDATED " + str(run_root), flush=True)
    except Exception as error:
        report["status"] = "failed"
        report["error"] = str(error)
        save()
        try:
            (run_root / "failure-dom.txt").write_text(browser.js("document.body.innerText"), encoding="utf-8")
            browser.screenshot(run_root / "failure.png")
        except Exception:
            pass
        raise
    finally:
        chrome.terminate()
        chrome.wait(timeout=20)
        ui.terminate()
        ui.wait(timeout=20)
        chrome_log.close()
        for stream in logs:
            stream.close()


if __name__ == "__main__":
    main()
