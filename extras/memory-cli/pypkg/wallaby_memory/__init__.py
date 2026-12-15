# wallaby-agent-rules 1.5.4 (memory-cli)
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 WALLABY DATA PTY LTD (https://github.com/Dawncoral/wallaby-memory)
"""Entry point of the `wallaby-memory` wheel.

The core is the same file a repository checkout runs (`extras/memory-cli/wallaby_memory.py`). It ships inside
`tree/` with the files it installs, at the same relative paths, and finds them next to itself."""
import importlib.util
from pathlib import Path

_CORE = Path(__file__).resolve().parent / "tree" / "extras" / "memory-cli" / "wallaby_memory.py"


def main(argv=None):
    spec = importlib.util.spec_from_file_location("wallaby_memory_core", _CORE)
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    return core.main(argv)
