#!/usr/bin/env python3
"""Run every test suite and demo in this repository, the same ones CI runs, and say which passed.

    python3 run_tests.py          # all of them; exit 0 when every one passed
    python3 run_tests.py -v       # also print each suite's own output

Standard library only. No model, API key or network. Python 3.9 or newer; on Windows use `python` or `py`.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
SUITES = [
    ("shared source blocks", [PY, "extras/embed.py", "check"]),
    ("governance and quickstart", [PY, "-m", "unittest", "discover", "-s", "extras/memory-governance/tests"]),
    ("installer CLI", [PY, "-m", "unittest", "discover", "-s", "extras/memory-cli/tests"]),
    ("Memory MCP smoke test", [PY, "extras/memory-mcp/smoke_test.py"]),
    ("LongMemEval kit, offline", [PY, "-m", "unittest", "discover", "-s", "extras/benchmarks/longmemeval/tests"]),
    ("Skill Forge MCP smoke test", [PY, "extras/skill-forge/mcp/smoke_test.py"]),
    ("hot reload", [PY, "extras/hot_reload_test.py"]),
    ("quickstart demo", [PY, "extras/memory-governance/quickstart.py", "demo"]),
    ("two agents and a growing project", [PY, "examples/growing-project/demo.py"]),
]


def main():
    verbose = "-v" in sys.argv[1:]
    # Bytecode stays out of the repository, and out of $HOME on macOS's own Python, which some tests watch.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", WALLABY_MEMORY_NO_NETWORK="1")
    failed = []
    for name, cmd in SUITES:
        start = time.time()
        r = subprocess.run(cmd, cwd=HERE, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        took = time.time() - start
        print("%-4s %-34s %5.1fs" % ("PASS" if r.returncode == 0 else "FAIL", name, took))
        if verbose or r.returncode:
            print((r.stdout + r.stderr).rstrip()[-4000:])
        if r.returncode:
            failed.append(name)
    print("\n%d of %d passed on Python %s" % (len(SUITES) - len(failed), len(SUITES), sys.version.split()[0]))
    if failed:
        print("failed: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
