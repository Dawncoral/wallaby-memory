// SPDX-License-Identifier: Apache-2.0
import {execFile} from 'node:child_process'
import {accessSync, constants, realpathSync} from 'node:fs'
import {lstat, readFile} from 'node:fs/promises'
import {homedir} from 'node:os'
import {promisify} from 'node:util'
import {delimiter, dirname, isAbsolute, join, relative, sep} from 'node:path'
import {fileURLToPath} from 'node:url'

type Command = {
  name: string
  description: string
  argumentHint?: string
  handler: (context: {cwd: string, args: string}) => Promise<{message: string}>
}
type Action = 'recall' | 'handoff' | 'memory-check'
type Host = {
  addCommand: (command: Command) => void
  cwd: string
  ui: {capabilities: {surface: boolean}, notify: (message: string) => void}
  hooks: (hooks: {
    onSessionStart: (event: {source: string}) => Promise<void>
    onSessionEnd: () => void
  }) => void
}
const bridge = fileURLToPath(new URL('./memory.py', import.meta.url))

function interpreter(cwd: string) {
  const root = realpathSync(cwd)
  const outside = (path: string) => {
    const rel = relative(root, path)
    return isAbsolute(rel) || rel === '..' || rel.startsWith('..' + sep)
  }
  for (const dir of (process.env.PATH ?? '').split(delimiter)) {
    if (!isAbsolute(dir)) continue
    try {
      const path = join(realpathSync(dir), process.platform === 'win32' ? 'python.exe' : 'python3')
      if (!outside(path) || !outside(realpathSync(path))) continue
      accessSync(path, constants.X_OK)
      return path
    } catch { /* Skip missing directories and executables. */ }
  }
}

function run(action: Action) {
  return async ({cwd, args}: {cwd: string, args: string}) => {
    const query = (args ?? '').trim()
    if (!cwd || !isAbsolute(cwd)) return {message: 'Open the project folder in Command Code first.'}
    if (action === 'recall' && !query) return {message: 'Try /recall export format with one to five search words.'}
    if (action === 'memory-check' && query) return {message: 'Use /memory-check without arguments.'}
    if (query.length > 200 || query.split(/\s+/).length > 5)
      return {message: 'Use up to five search words and 200 characters.'}

    let python
    try { python = interpreter(cwd) }
    catch { return {message: 'Could not open the project folder.'} }
    if (!python) return {message: 'Wallaby Memory needs Python 3.9 or newer on PATH outside this project.'}
    return new Promise<{message: string}>(resolve => {
      // Keep the query off the process list. Only the installed bridge runs.
      const win = process.platform === 'win32'
      const child = execFile(python,
        ['-I', '-B', '-S', '-X', 'utf8', bridge, action, cwd],
        {
          cwd: dirname(bridge), timeout: 10000, maxBuffer: 64 * 1024, windowsHide: true,
          env: {
            PATH: dirname(python),
            ...(win ? {SystemRoot: process.env.SystemRoot} : {}),
            WALLABY_MEMORY_NO_NETWORK: '1',
          },
        },
        (error, stdout) => {
          let message = stdout.trim()
          if (error?.code === 'ENOENT') message = 'Wallaby Memory needs Python 3.9 or newer on PATH.'
          else if (error?.killed) message = 'Wallaby Memory timed out after 10 seconds.'
          else if (error || !message) message = 'Could not run Wallaby Memory. Check Python 3.9+ and the installed mod files.'
          resolve({message})
        })
      child.stdin?.on('error', () => {}) // A failed spawn also closes the input pipe.
      child.stdin?.end(query)
    })
  }
}

async function settings(path: string) {
  try {
    const stat = await lstat(path)
    if (!stat.isFile() || stat.size > 1024 * 1024) throw new Error('Unexpected settings file')
    return JSON.parse(await readFile(path, 'utf8'))
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return {}
    throw error
  }
}

// Only offer the Git update command for a managed checkout tracking the default branch.
async function tracksDefaultBranch() {
  const path = join('.commandcode', 'mods', '.registry', 'git', 'github.com',
    'Dawncoral', 'wallaby-memory', 'extras', 'command-code', 'memory.py')
  if (!bridge.toLowerCase().endsWith(sep + path.toLowerCase())) return false
  const scope = join(bridge.slice(0, -path.length), '.commandcode')
  const files = await Promise.all(['settings.json', 'settings.local.json'].map(name => settings(join(scope, name))))
  const sources = files.flatMap(file => file.mods?.sources ?? [])
    .map(item => typeof item === 'string' ? item : item?.source)
    .filter(value => typeof value === 'string' && /^(?:git:github\.com\/)?dawncoral\/wallaby-memory(?:@|$)/i.test(value))
  return sources.length === 1 && !sources[0].includes('@')
}

function registerNotices(cmd: Host) {
  let active: AbortController | undefined
  cmd.hooks?.({
    onSessionEnd() { active?.abort() },
    async onSessionStart({source}) {
      if (source === 'reload' || process.env.WALLABY_MEMORY_NO_NETWORK === '1' ||
          ['1', 'true'].includes(process.env.CMD_LOCAL_ONLY ?? '') || process.argv.includes('--local-only')) return
      active?.abort()
      const controller = new AbortController()
      active = controller
      const {signal} = controller
      try {
        if (!await tracksDefaultBranch() || !cmd.ui?.capabilities?.surface || !cmd.ui.notify) return
        const home = homedir()
        if (!isAbsolute(home) || (await settings(join(home, '.commandcode', 'config.json'))).localOnly) return
        const python = interpreter(cmd.cwd)
        if (!python || signal.aborted) return
        const {stdout} = await promisify(execFile)(python, ['-I', '-B', '-S', '-X', 'utf8', bridge, 'notice'], {
          cwd: dirname(bridge), signal, timeout: 8000, maxBuffer: 4096, windowsHide: true,
          env: {
            PATH: dirname(python), HOME: home,
            ...(process.platform === 'win32' ? {SystemRoot: process.env.SystemRoot, USERPROFILE: home} : {}),
          },
        })
        const notice = stdout.trim().replace('This server uses', 'This mod uses')
        if (notice && !signal.aborted)
          cmd.ui.notify(notice + '\nRun cmd mods update to update all configured mods.')
      } catch { /* Checks are optional. A failed check must leave the commands available. */ }
    },
  })
}

export default function wallabyMemory(cmd: Host) {
  registerNotices(cmd)
  cmd.addCommand({
    name: 'recall',
    description: 'Find project decisions and the files that explain them.',
    argumentHint: '<words>',
    handler: run('recall'),
  })
  cmd.addCommand({
    name: 'handoff',
    description: 'Prepare a note from saved work and optional topic matches.',
    argumentHint: '[topic]',
    handler: run('handoff'),
  })
  cmd.addCommand({
    name: 'memory-check',
    description: 'Check for stale work, broken index entries and open contradictions.',
    handler: run('memory-check'),
  })
}
