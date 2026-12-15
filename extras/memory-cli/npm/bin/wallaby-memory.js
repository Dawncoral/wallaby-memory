#!/usr/bin/env node
// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 WALLABY DATA PTY LTD (https://github.com/Dawncoral/wallaby-memory)
"use strict";
// Thin launcher: find a Python 3 interpreter and run the Python core with the same arguments.
// No logic lives here, so `npx wallaby-memory ...` and `uvx wallaby-memory ...` behave the same.
const { spawnSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const core = [
  path.join(__dirname, "..", "core", "extras", "memory-cli", "wallaby_memory.py"), // packed layout
  path.join(__dirname, "..", "..", "wallaby_memory.py"),                           // repo checkout
].find((p) => fs.existsSync(p));

const candidates = process.env.WALLABY_MEMORY_PYTHON
  ? [[process.env.WALLABY_MEMORY_PYTHON]]
  : process.platform === "win32"
    ? [["py", "-3"], ["python"], ["python3"]]
    : [["python3"], ["python"]];

function usable(cmd) {
  const probe = ["-c", "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)"];
  const r = spawnSync(cmd[0], cmd.slice(1).concat(probe), { stdio: "ignore" });
  return !r.error && r.status === 0;
}

if (!core) {
  console.error("wallaby-memory: the Python core is missing from this package.");
  process.exit(1);
}
const py = candidates.find(usable);
if (!py) {
  console.error(
    "wallaby-memory needs Python 3.9 or newer on PATH (tried: " +
      candidates.map((c) => c.join(" ")).join(", ") +
      "). Install Python, or run: uvx wallaby-memory init"
  );
  process.exit(1);
}
const r = spawnSync(py[0], py.slice(1).concat([core], process.argv.slice(2)), { stdio: "inherit" });
process.exit(r.status === null ? 1 : r.status);
