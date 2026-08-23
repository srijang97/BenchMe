import test from 'node:test'
import assert from 'node:assert/strict'
import { chmod, mkdtemp, mkdir, readFile, writeFile, readdir } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const RUN_BATCH = join(ROOT, 'run_batch.sh')
const BASH = process.env.BASH_FOR_TESTS ?? 'C:\\Program Files\\Git\\bin\\bash.exe'

function bashPath(value) {
  if (process.platform !== 'win32') return value
  return `/${value[0].toLowerCase()}${value.slice(2).replaceAll('\\', '/')}`
}

async function run(command, args, options = {}) {
  return await new Promise((resolvePromise) => {
    const child = spawn(command, args, { ...options, stdio: ['ignore', 'pipe', 'pipe'] })
    let stdout = ''
    let stderr = ''
    child.stdout.on('data', (chunk) => { stdout += chunk })
    child.stderr.on('data', (chunk) => { stderr += chunk })
    child.on('close', (code, signal) => resolvePromise({ code, signal, stdout, stderr }))
  })
}

async function fixture() {
  const root = await mkdtemp(join(tmpdir(), 'benchme-batch-'))
  const cases = []
  for (const id of ['case-b', 'case-a', 'case-c']) {
    const workspace = join(root, `source-${id}`)
    await mkdir(workspace)
    const prompt = join(root, `${id}.prompt`)
    await writeFile(prompt, id)
    cases.push({ case_id: id, workspace: bashPath(workspace), prompt_file: bashPath(prompt), quarter_image: 'fake-image', network_name: `fake-net-${id}` })
  }
  const manifest = join(root, 'manifest.jsonl')
  await writeFile(manifest, cases.map((item) => JSON.stringify(item)).join('\n') + '\n')
  return { root, cases, manifest }
}

test('batch launcher rejects unsupported jobs before any attempt', async () => {
  const { root, manifest } = await fixture()
  const output = join(root, 'out')
  const result = await run(BASH, [bashPath(RUN_BATCH), '3', bashPath(manifest), bashPath(output)], { env: { ...process.env, RUN_CASE_COMMAND: bashPath(join(root, 'never-run.sh')) } })
  assert.notEqual(result.code, 0)
  assert.match(result.stderr, /jobs must be one of 1, 2, or 4/)
})

test('batch launcher preserves input order, isolates roots, and makes one attempt per case', async () => {
  const { root, cases, manifest } = await fixture()
  const fake = join(root, 'fake-run-case.sh')
  await writeFile(fake, '#!/usr/bin/env bash\nset -euo pipefail\nworkspace=$1\nprompt=$2\nevidence=$3\nprintf "%s\\n" "$workspace" >> "' + bashPath(join(root, 'seen-workspaces')) + '"\nprintf "{\\"terminal\\":true}\\n" > "$evidence/terminal.json"\n')
  await chmod(fake, 0o755)
  const output = join(root, 'out')
  const result = await run(BASH, [bashPath(RUN_BATCH), '2', bashPath(manifest), bashPath(output)], { env: { ...process.env, RUN_CASE_COMMAND: bashPath(fake) } })
  assert.equal(result.code, 0, result.stderr)
  const aggregate = JSON.parse(await readFile(join(output, 'aggregate.json'), 'utf8'))
  assert.deepEqual(aggregate.cases.map((item) => item.case_id), cases.map((item) => item.case_id))
  assert.deepEqual(aggregate.cases.map((item) => item.attempts), [1, 1, 1])
  const seen = (await readFile(join(root, 'seen-workspaces'), 'utf8')).trim().split('\n')
  assert.equal(new Set(seen).size, 3)
  assert.equal((await readdir(join(output, 'cases'))).length, 3)
})

test('batch launcher fails closed when a case has no terminal record and never retries it', async () => {
  const { root, manifest } = await fixture()
  const counter = join(root, 'attempts')
  const fake = join(root, 'fake-run-case.sh')
  await writeFile(fake, '#!/usr/bin/env bash\nset -euo pipefail\nprintf "x\\n" >> "' + bashPath(counter) + '"\nexit 0\n')
  await chmod(fake, 0o755)
  const result = await run(BASH, [bashPath(RUN_BATCH), '1', bashPath(manifest), bashPath(join(root, 'out'))], { env: { ...process.env, RUN_CASE_COMMAND: bashPath(fake) } })
  assert.notEqual(result.code, 0)
  assert.match(result.stderr, /missing terminal record/)
  assert.equal((await readFile(counter, 'utf8')).trim().split('\n').length, 3)
})
