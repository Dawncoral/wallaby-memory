// SPDX-License-Identifier: Apache-2.0
import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {appendFileSync, chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync,
  readFileSync, readdirSync, rmSync, symlinkSync, writeFileSync} from 'node:fs'
import {homedir, tmpdir} from 'node:os'
import {delimiter, join} from 'node:path'
import {fileURLToPath, pathToFileURL} from 'node:url'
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

// Recreate a managed checkout. Replace only the GitHub response in the temporary MCP copy.
async function install(t, {scope = 'user', ref = '', surface = true, release = '99.0.1'} = {}) {
  const home = project(t, {release})
  const cwd = project(t, {'MEMORY.md': 'private project note'})
  const settings = join(scope === 'user' ? home : cwd, '.commandcode')
  const repo = join(settings, 'mods/.registry/git/github.com/Dawncoral/wallaby-memory')
  const mcp = 'extras/memory-mcp/wallaby_memory_mcp.py'
  for (const name of [mcp, 'extras/memory-governance/memory_governance.py', 'templates/health_check.py',
    'extras/command-code/memory.py', 'extras/command-code/wallaby-memory.ts']) {
    mkdirSync(join(repo, name, '..'), {recursive: true})
    copyFileSync(new URL('../../' + name, import.meta.url), join(repo, name))
  }
  appendFileSync(join(repo, mcp), `
def _github_release(timeout):
    with (Path.home() / "requests").open("a", newline="\\n") as log:
        log.write("GET\\n")
    return (Path.home() / "release").read_text() or None
`)
  const source = 'Dawncoral/wallaby-memory' + ref
  const sources = scope === 'user' ? [source] : [{source}]
  writeFileSync(join(settings, 'settings.json'), JSON.stringify({mods: {sources}}))
  const state = join(home, '.wallaby-memory/updates.json')
  for (const [key, value] of Object.entries({HOME: home, USERPROFILE: home,
    WALLABY_MEMORY_NO_NETWORK: '0', CMD_LOCAL_ONLY: '0'})) {
    const previous = process.env[key]
    process.env[key] = value
    t.after(() => {
      if (previous === undefined) delete process.env[key]
      else process.env[key] = previous
    })
  }
  assert.equal(homedir(), home)
  const messages = []
  const {default: mod} = await import(pathToFileURL(join(repo, 'extras/command-code/wallaby-memory.ts')))
  const session = (register = mod) => {
    let hooks
    register({cwd, addCommand() {}, hooks: h => { hooks = h },
      ui: {capabilities: {surface}, notify: message => messages.push(message)}})
    return hooks
  }
  const start = (source = 'startup') => session().onSessionStart({source})
  return {home, cwd, settings, state, start, session, messages, repo}
}

test('a stable release appears once across sessions, using the MCP cache and a six-hour interval', async t => {
  const {home, cwd, state, start, messages} = await install(t)
  const before = snapshot(cwd)
  await start()
  assert.equal(messages.length, 1)
  assert.match(messages[0], /releases\/tag\/v99\.0\.1/)
  assert.match(messages[0], /cmd mods update.*all configured mods/)
  const saved = JSON.parse(readFileSync(state))
  assert.equal(saved.notified, '99.0.1')
  writeFileSync(join(home, 'release'), '99.0.2')
  await start('resume')
  assert.equal(messages.length, 1)
  assert.equal(readFileSync(join(home, 'requests'), 'utf8'), 'GET\n')
  writeFileSync(state, JSON.stringify({...saved, checked: saved.checked - 21601, attempt: saved.attempt - 21601}))
  await start()
  assert.equal(messages.length, 2)
  assert.match(messages[1], /v99\.0\.2/)
  assert.equal(snapshot(cwd), before)
})

test('project installs share a pending MCP notice and concurrent sessions cannot both claim it', async t => {
  const {home, state, start, messages} = await install(t, {scope: 'project'})
  mkdirSync(join(state, '..'), {recursive: true})
  const now = Math.floor(Date.now() / 1000)
  writeFileSync(state, JSON.stringify({enabled: true, latest: '99.0.1', checked: now, attempt: now}))
  await Promise.all([start(), start()])
  assert.equal(messages.length, 1)
  assert.equal(existsSync(join(home, 'requests')), false)
  assert.equal(JSON.parse(readFileSync(state)).notified, '99.0.1')
})

test('MCP and the mod take turns reporting new versions without duplicating a notice', async t => {
  const {home, cwd, state, start, messages, repo} = await install(t)
  const read = () => execFileSync(process.platform === 'win32' ? 'python.exe' : 'python3',
    ['-I', '-B', '-S', '-X', 'utf8', '-c', `
import sys
sys.path.insert(0, sys.argv[1])
import wallaby_memory_mcp as m
mem = m.Memory(sys.argv[2])
m.start_release_checks(mem)
assert mem.notices.ready.wait(5)
try:
    text, error = m.t_read(mem, {})
    assert not error
    print(text)
finally:
    mem.notices.stop()
`, join(repo, 'extras/memory-mcp'), cwd], {encoding: 'utf8', timeout: 10000})
  assert.match(read(), /\[update\].*99\.0\.1/)
  await start()
  assert.deepEqual(messages, [])
  writeFileSync(join(home, 'release'), '99.0.2')
  writeFileSync(state, JSON.stringify({...JSON.parse(readFileSync(state)), attempt: 1, checked: 1}))
  await start()
  assert.match(messages[0], /99\.0\.2/)
  assert.doesNotMatch(read(), /\[update\]/)
})

test('the CLI opt-out, offline mode, local-only host and reload leave the shared state alone', async t => {
  const {home, settings, state, start, session, messages} = await install(t)
  await start('reload')
  await session(register).onSessionStart({source: 'startup'}) // local checkout
  const hooks = session()
  const starting = hooks.onSessionStart({source: 'startup'})
  hooks.onSessionEnd()
  await starting
  process.env.WALLABY_MEMORY_NO_NETWORK = '1'
  await start()
  process.env.WALLABY_MEMORY_NO_NETWORK = '0'
  process.env.CMD_LOCAL_ONLY = '1'
  await start()
  process.env.CMD_LOCAL_ONLY = '0'
  writeFileSync(join(settings, 'config.json'), '{"localOnly":true}')
  await start()
  assert.equal(existsSync(state), false)
  writeFileSync(join(settings, 'config.json'), '{}')
  mkdirSync(join(state, '..'), {recursive: true})
  writeFileSync(state, '{"enabled":false}')
  await start()
  assert.equal(readFileSync(state, 'utf8'), '{"enabled":false}')
  assert.equal(existsSync(join(home, 'requests')), false)
  assert.deepEqual(messages, [])
})

for (const options of [{ref: '@v1.5.5'}, {surface: false}]) {
  test('skip checks for ' + (options.ref ? 'pinned sources' : 'headless sessions'), async t => {
    const {state, messages, start} = await install(t, options)
    await start()
    assert.equal(existsSync(state), false)
    assert.deepEqual(messages, [])
  })
}

const current = readFileSync(new URL('../memory-mcp/wallaby_memory_mcp.py', import.meta.url), 'utf8')
  .match(/^RULES_VERSION = "([^"]+)"/m)[1]
for (const release of [current, '']) {
  test('stay silent when ' + (release ? 'already current' : 'the lookup fails'), async t => {
    const {state, messages, start} = await install(t, {release})
    await start()
    const saved = JSON.parse(readFileSync(state))
    assert.ok(saved.attempt)
    assert.equal(saved.notified, undefined)
    assert.deepEqual(messages, [])
  })
}
