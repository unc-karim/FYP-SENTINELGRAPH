"""Run a command and record wall time, CPU time and peak resident memory of its process tree (psutil polling).

    python experiments/live_identifier_validation/week8_timed.py --out stats.json -- python -m outcome_verification.batch ...
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

import psutil


def run(command, interval=0.05):
    start = time.perf_counter()
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL)
    root = psutil.Process(proc.pid)
    peak, cpu = 0, {}
    while proc.poll() is None:
        try:
            tree = [root, *root.children(recursive=True)]
            rss = 0
            for p in tree:
                try:
                    info = p.memory_info()
                    rss += info.rss
                    t = p.cpu_times()
                    cpu[p.pid] = t.user + t.system
                except psutil.Error:
                    pass
            peak = max(peak, rss)
        except psutil.Error:
            pass
        time.sleep(interval)
    wall = time.perf_counter() - start
    return {"command": command, "exit_code": proc.returncode, "wall_seconds": wall,
            "cpu_seconds": sum(cpu.values()), "peak_rss_mib": peak / 2**20,
            "cpu_percent_of_one_core": 100 * sum(cpu.values()) / wall if wall else None}


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", required=True)
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = p.parse_args()
    command = a.command[1:] if a.command and a.command[0] == "--" else a.command
    stats = run(command)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=1)
    print(json.dumps({k: v for k, v in stats.items() if k != "command"}), file=sys.stderr)
    sys.exit(stats["exit_code"])


if __name__ == "__main__":
    main()
