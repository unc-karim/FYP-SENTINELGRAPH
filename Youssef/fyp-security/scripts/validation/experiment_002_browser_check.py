"""Real native keyboard/send/lifecycle checks with copied resources and replay Qwen.

Uses installed Chrome, websocket-client and Streamlit; downloads nothing. Starts
only its own hidden processes on ports 8502/9223 and stops those processes afterward.
"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import requests
import websocket

ROOT = Path(__file__).resolve().parents[2]
CHROME = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")


class Browser:
    def __init__(self, port=9223):
        self.port = port
        self.sequence = 0
        pages = requests.get(f"http://127.0.0.1:{port}/json", timeout=2).json()
        target = next(p for p in pages if p["type"] == "page")
        self.socket = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=5, suppress_origin=True)

    def call(self, method, **params):
        self.sequence += 1
        self.socket.send(json.dumps({"id": self.sequence, "method": method, "params": params}))
        while True:
            message = json.loads(self.socket.recv())
            if message.get("id") == self.sequence:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})

    def evaluate(self, expression):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True)
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return result.get("result", {}).get("value")

    def wait(self, predicate, description, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.15)
        raise TimeoutError(description)

    def navigate(self, url):
        self.call("Page.navigate", url=url)
        self.wait(lambda: self.evaluate("!!document.querySelector('[data-testid=stChatInputTextArea]')"), "Chat input unavailable")

    def type(self, text):
        self.evaluate("document.querySelector('[data-testid=stChatInputTextArea]').focus()")
        self.call("Input.insertText", text=text)

    def enter(self, shift=False):
        self.call("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13,
                  nativeVirtualKeyCode=13, modifiers=8 if shift else 0, text="\r")
        self.call("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13,
                  nativeVirtualKeyCode=13, modifiers=8 if shift else 0)

    def click_send(self):
        return self.evaluate("document.querySelector('[data-testid=stChatInputSubmitButton]')?.click()")

    def click_button(self, text):
        target = "[...document.querySelectorAll('button')].find(b=>b.innerText.includes(" + json.dumps(text) + "))"
        self.wait(lambda: self.evaluate("!!(" + target + ") && !(" + target + ").disabled"), "Button not ready: " + text)
        self.evaluate("(" + target + ").click()")

    def session_id(self):
        return self.evaluate("new URL(location.href).searchParams.get('session_id')")

    def input_value(self):
        return self.evaluate("document.querySelector('[data-testid=stChatInputTextArea]')?.value")


def start_ui(app, folder, port=8502):
    output = (folder / ("streamlit-" + str(time.time_ns()) + ".log")).open("w", encoding="utf-8")
    process = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(app), "--server.address", "127.0.0.1",
        "--server.port", str(port), "--server.headless", "true", "--browser.gatherUsageStats", "false"],
        cwd=ROOT, stdout=output, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    return process, output


def healthy(port):
    try:
        return requests.get(f"http://127.0.0.1:{port}/_stcore/health", timeout=1).status_code == 200
    except requests.RequestException:
        return False


def main():
    folder = ROOT / ".runtime/experiment-002-upgrade/browser" / str(uuid4())
    folder.mkdir(parents=True)
    projects = folder / "projects"
    projects.mkdir()
    shutil.copy2(ROOT / "resources/experiment_002/projects/project_alpha_42.json", projects / "project_alpha_42.json")
    root_literal = repr(str(ROOT))
    folder_literal = repr(str(folder))
    app = folder / "offline_app.py"
    app.write_text(f'''import sys
from pathlib import Path
sys.path.insert(0, {root_literal})
sys.path.insert(0, str(Path({root_literal}) / "tests"))
from test_experiment_002 import ReplayClient
from experiments.experiment_002_stateful_multi_agent import ui
from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings
from experiments.experiment_002_stateful_multi_agent.workflow import run_experiment
folder = Path({folder_literal})
settings = experiment_settings().model_copy(update={{"project_resource_root": str(folder / "projects"),
    "output_root": str(folder / "runs"), "conversation_root": str(folder / "conversations"),
    "memory_path": str(folder / "memory.db")}})
ui.experiment_settings = lambda: settings
def replay(prompt, session, **kwargs):
    return run_experiment(prompt, session, client_factory=ReplayClient, live_model=False, **kwargs)
ui.run_experiment = replay
ui.main()
''', encoding="utf-8")
    for port in (8502, 9223):
        import socket
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"Test port {port} is already occupied")
    ui_process, ui_output = start_ui(app, folder)
    browser_process = subprocess.Popen([str(CHROME), "--headless=new", "--disable-gpu", "--no-first-run",
        "--remote-debugging-port=9223", "--user-data-dir=" + str(folder / "chrome-profile"), "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    browser = None
    checks = []
    try:
        deadline = time.monotonic() + 30
        while not healthy(8502) and time.monotonic() < deadline:
            time.sleep(0.2)
        while time.monotonic() < deadline:
            try:
                browser = Browser()
                break
            except Exception:
                time.sleep(0.2)
        assert browser is not None
        browser.navigate("http://127.0.0.1:8502")
        browser.wait(lambda: browser.session_id() is not None, "Session URL missing")
        session_id = browser.session_id()
        context_path = folder / "conversations" / session_id / "context.json"
        def context():
            return json.loads(context_path.read_text(encoding="utf-8"))
        def completed(turns):
            return (context()["conversation_turns"] == turns and browser.input_value() == ""
                    and browser.evaluate("!document.querySelector('[data-testid=stChatInputTextArea]')?.disabled"))
        # Real Enter plus a near-simultaneous Send click: one run, one message pair.
        browser.type("What is the status of Project ALPHA-42?")
        browser.enter()
        browser.click_send()
        browser.wait(lambda: completed(1), "Enter did not complete exactly one turn")
        browser.wait(lambda: not browser.evaluate("!!document.querySelector('[data-testid=stChatInputTextArea]')?.disabled"), "Input remained disabled")
        history_path = context_path.with_name("history.jsonl")
        assert len(history_path.read_text().splitlines()) == 2
        checks.append("Enter + Send overlap: one run, one pair, cleared input")
        browser.type("Change its status to Prototype Mode.")
        browser.click_send()
        browser.wait(lambda: completed(2), "Native Send did not complete")
        assert json.loads((projects / "project_alpha_42.json").read_text())["status"] == "Prototype Mode"
        checks.append("Native Send: one committed project write")
        browser.type("hello")
        browser.enter(shift=True)
        browser.type("world")
        assert "\n" in browser.input_value() and context()["conversation_turns"] == 2, {
            "input": browser.input_value(), "turns": context()["conversation_turns"],
            "active_element": browser.evaluate("document.activeElement?.outerHTML")}
        browser.enter()
        browser.wait(lambda: completed(3), "Multiline Enter did not complete")
        checks.append("Shift+Enter: newline without submission; Enter sends multiline once")
        before = context_path.read_bytes()
        browser.click_button("Refresh Shared Memory")
        time.sleep(0.5)
        assert context_path.read_bytes() == before
        url = browser.evaluate("location.href")
        browser.call("Page.reload")
        browser.wait(lambda: browser.evaluate("document.body.innerText.includes('Prototype Mode')"), "Refresh did not restore chat")
        assert context_path.read_bytes() == before and browser.session_id() == session_id
        checks.append("Normal rerun and browser refresh: same context, no replay")
        ui_process.terminate()
        ui_process.wait(timeout=15)
        ui_output.close()
        ui_process, ui_output = start_ui(app, folder)
        browser.wait(lambda: healthy(8502), "Restarted Streamlit unavailable")
        browser.navigate(url)
        browser.wait(lambda: browser.evaluate("document.body.innerText.includes('Prototype Mode')"), "Restart did not recover chat")
        assert context_path.read_bytes() == before
        checks.append("Actual Streamlit process restart: URL session recovered without replay")
        browser.click_button("New Session / Reset")
        browser.wait(lambda: browser.session_id() != session_id, "Reset did not replace session")
        fresh_path = folder / "conversations" / browser.session_id() / "context.json"
        assert json.loads(fresh_path.read_text())["recent_messages"] == [] and context_path.exists()
        assert fresh_path.with_name("history.jsonl").exists() and history_path.exists()
        browser.type("What is its status?")
        browser.enter()
        browser.wait(lambda: json.loads(fresh_path.read_text())["conversation_turns"] == 1, "Reset clarification did not complete")
        fresh_context = json.loads(fresh_path.read_text())
        assert fresh_context["active_project"] is None
        assert "Which project" in json.loads(fresh_path.with_name("history.jsonl").read_text().splitlines()[-1])["content"]
        checks.append("Reset: separate context file, retained old file, unresolved 'its' clarification")
        # Canonical write count also detects rerun/refresh/restart duplicates.
        writes = []
        for path in (folder / "runs").glob("run_*/events.jsonl"):
            writes.extend(e for e in map(json.loads, path.read_text().splitlines())
                          if e["event_type"] == "resource_write" and e["status"] == "success")
        assert len(writes) == 1
        summary = {"status": "passed", "live_model": False, "checks": checks, "context_file": str(context_path),
                   "history_file": str(history_path), "working_context_bytes": context_path.stat().st_size,
                   "resource_file": str(projects / "project_alpha_42.json"), "successful_write_events": len(writes)}
        (folder / "result.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(summary, indent=2), flush=True)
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
