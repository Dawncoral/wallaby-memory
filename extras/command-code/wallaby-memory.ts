// SPDX-License-Identifier: Apache-2.0
import {execFile} from 'node:child_process'
import {accessSync, constants, realpathSync} from 'node:fs'
import {delimiter, dirname, isAbsolute, join, relative, sep} from 'node:path'
import {fileURLToPath} from 'node:url'

type Command = {
  name: string
  description: string
  argumentHint?: string
  handler: (context: {cwd: string, args: string}) => Promise<{message: string}>
}
type Action = 'recall' | 'handoff' | 'memory-check'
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

export default function wallabyMemory(cmd: {addCommand: (command: Command) => void}) {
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
