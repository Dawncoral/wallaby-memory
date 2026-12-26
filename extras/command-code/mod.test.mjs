// SPDX-License-Identifier: Apache-2.0
import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {chmodSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {delimiter, join} from 'node:path'
import {fileURLToPath} from 'node:url'
import register from './wallaby-memory.ts'

function load() {
  const commands = new Map()
  register({addCommand: c => commands.set(c.name, c)})
  return commands
}
const commands = load()
async function run(cwd, command, args = '') {
  const result = await commands.get(command).handler({cwd, args})
  assert.deepEqual(Object.keys(result), ['message'])
  assert.ok(result.message)
  return result.message
}
function project(t, files = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'memory test '))
  t.after(() => rmSync(dir, {recursive: true, force: true}))
  for (const [name, text] of Object.entries(files)) {
    mkdirSync(join(dir, name, '..'), {recursive: true})
    writeFileSync(join(dir, name), text)
  }
  return dir
}
function snapshot(root) {
  const digest = createHash('sha256')
  for (const name of readdirSync(root, {recursive: true, withFileTypes: true})) {
    digest.update(name.name)
    if (name.isFile()) digest.update(readFileSync(join(name.parentPath, name.name)))
  }
  return digest.digest('hex')
}

test('the package exposes exactly three commands, including after reload', () => {
  const pkg = JSON.parse(readFileSync(new URL('../../package.json', import.meta.url)))
  assert.deepEqual(pkg.commandcode.mods, ['./extras/command-code/wallaby-memory.ts'])
  assert.deepEqual([...commands.keys()], ['recall', 'handoff', 'memory-check'])
  assert.deepEqual([...load().keys()], [...commands.keys()])
})

test('the bundled project gives a cited answer and stays byte-identical', async () => {
  const root = fileURLToPath(new URL('../../examples/first-success/', import.meta.url))
  const before = snapshot(root)
  const result = await run(root, 'recall', 'CSV')
  assert.match(result, /MEMORY\.md:\d+.*UTF-8 CSV/)
  assert.match(result, /docs\/export-decision\.md/)
  assert.match(await run(root, 'recall', 'export format'), /NOW\.md:\d+/)
  assert.match(await run(root, 'recall', 'absent-zebra'), /Nothing|no match/i)
  assert.match(await run(root, 'handoff', 'CSV'), /Recent log[\s\S]+Topic [\s\S]*UTF-8 CSV/)
  assert.match(await run(root, 'memory-check'), /missing or skipped targets . 0/)
  assert.equal(snapshot(root), before)
})

test('the next call sees edits by another client, even with full-width input', async t => {
  const root = project(t, {'MEMORY.md': '- [2026-01-05] CSV version one'})
  assert.match(await run(root, 'recall', '\uFF23\uFF33\uFF36'), /version one/)
  writeFileSync(join(root, 'MEMORY.md'), '- [2026-01-06] CSV version two')
  assert.match(await run(root, 'recall', 'CSV'), /version two/)
  assert.doesNotMatch(await run(project(t, {'NOW.md': '# Isolated'}), 'recall', 'CSV'), /version two/)
})

test('reads the same records the Wallaby CLI writes, without touching the project', async t => {
  const root = project(t, {'decision.md': 'Use CSV for the shipping export.'})
  const python = process.platform === 'win32' ? 'python.exe' : 'python3'
  const call = (file, args) => execFileSync(python,
    ['-IB', fileURLToPath(new URL(file, import.meta.url)), ...args],
    {env: {...process.env, WALLABY_MEMORY_NO_NETWORK: '1'}, timeout: 30000})
  call('../memory-cli/wallaby_memory.py', ['init', '--target', root, '--hosts', 'none'])
  const write = (...args) => call('../memory-governance/memory_governance.py', ['--target', root, 'write', ...args])
  write('fact', '--section', 'Facts', '--text', 'Shipping exports use CSV.', '--source', 'decision.md')
  write('now', '--text', 'Finish the CSV parser', '--pointer', 'decision.md')
  write('index', '--update', '--text', 'Shipping CSV rules', '--path', 'decision.md')
  const before = snapshot(root)
  assert.match(await run(root, 'recall', 'CSV'), /MEMORY\.md:\d+.*Shipping exports use CSV.*decision\.md/)
  assert.match(await run(root, 'handoff'), /In flight[\s\S]*Finish the CSV parser/)
  assert.match(await run(root, 'memory-check'), /Recorded open contradictions . 0/)
  assert.equal(snapshot(root), before)
})

test('handoff distinguishes active work from old work and includes month volumes', async t => {
  const today = new Date().toISOString().slice(0, 10)
  const root = project(t, {
    'NOW.md': '## In flight\n- [2000-01-01] obsolete\n- [' + today + '] finish the export',
    'LOG.md': '# Split',
    'LOG/2025-05.md': '- [2025-05-01] Approved export fields',
  })
  const result = await run(root, 'handoff')
  assert.match(result, /NOW\.md:3.*finish the export/)
  assert.doesNotMatch(result, /obsolete/)
  assert.match(result, /LOG\/2025-05.md:1.*Approved export fields/)
})

test('checks reuse recorded contradictions, open receipts and split index entries', async t => {
  const root = project(t, {
    'NOW.md': '- [2000-01-01] stale',
    'INDEX.md': '- `INDEX/specs.md`',
    'INDEX/specs.md': '| `docs/missing.md` | older draft |',
    '.memory/contradictions.json': JSON.stringify({version: 1, contradictions: [
      {id: 'old', status: 'resolved'}, {id: 'format', status: 'open'}]}),
    '.memory/receipts.jsonl': [
      {type: 'impact', receipt: 'checked'}, {type: 'verification', receipt: 'checked'},
      {type: 'impact', receipt: 'pending-export'},
    ].map(row => JSON.stringify(row)).join('\n'),
    'scripts/health_check.py': 'raise RuntimeError("project code ran")',
  })
  const before = snapshot(root)
  const result = await run(root, 'memory-check')
  for (const word of ['stale', 'docs/missing.md', 'format', 'pending-export']) assert.ok(result.includes(word))
  assert.doesNotMatch(result, /- old\b|checked|project code ran/)
  assert.equal(snapshot(root), before)
})

test('an empty project gets setup instructions without a write', async t => {
  const root = project(t)
  for (const name of commands.keys())
    assert.match(await run(root, name, name === 'recall' ? 'topic' : ''), /init --hosts none/)
  assert.deepEqual(readdirSync(root), [])
  assert.match(await run(root, 'recall'), /Try \/recall/)
  assert.match(await run(root, 'recall', 'one two three four five six'), /five/)
  assert.match(await run(root, 'memory-check', '--write'), /without arguments/)
})

test('queries stay literal and terminal controls and common sensitive strings are filtered', async t => {
  const root = project(t, {'MEMORY.md': '- [2026-01-01] alpha user@example.org \x1b[31mvalue'})
  const before = snapshot(root)
  const result = await run(root, 'recall', 'alpha')
  assert.match(result, /REDACTED_EMAIL/)
  assert.doesNotMatch(result, /user@example|\x1b/)
  await run(root, 'recall', '$(touch injected)')
  assert.equal(snapshot(root), before)
})

test('bad governance input never yields a clean report', async t => {
  const root = project(t, {'MEMORY.md': '# Notes', '.memory/contradictions.json': '{'})
  assert.match(await run(root, 'memory-check'), /Could not read/)
})

test('out-of-project index paths are skipped and large responses are bounded', async t => {
  const root = project(t, {
    'INDEX.md': '| `../outside.md` | outside |\n' + ('| `docs/foo.md` | large ' + 'x'.repeat(200) + ' |\n').repeat(260),
    'MEMORY.md': '- [2026-10-20] large export needs approval',
  })
  assert.match(await run(root, 'memory-check'), /Skipped a private or out-of-project path/)
  const answer = await run(root, 'recall', 'large')
  assert.ok(answer.length < 5000)
  assert.match(answer, /Showing up to six index rows/)
  assert.match(answer, /MEMORY\.md:1.*large export needs approval/)
})

test('a linked memory file cannot disclose a sibling project', {skip: process.platform === 'win32'}, async t => {
  const sibling = project(t, {'MEMORY.md': 'private sibling note'})
  const root = project(t)
  symlinkSync(join(sibling, 'MEMORY.md'), join(root, 'MEMORY.md'))
  assert.match(await run(root, 'recall', 'sibling'), /Could not read/)
})

test('project executables on PATH are ignored', {skip: process.platform === 'win32'}, async t => {
  const root = project(t, {'NOW.md': '# Work', 'bin/python3': '#!/bin/sh\necho injected'})
  chmodSync(join(root, 'bin/python3'), 0o755)
  const previous = process.env.PATH
  try {
    process.env.PATH = join(root, 'bin')
    assert.match(await run(root, 'handoff'), /needs Python/)
    process.env.PATH += delimiter + previous
    assert.match(await run(root, 'handoff'), /Project handoff/)
  } finally { process.env.PATH = previous }
})
