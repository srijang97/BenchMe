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
  await writeFile(fake, '#!/usr/bin/env bash\nset -euo pipefail\nworkspace=$1\nprompt=$2\nevidence=$3\nprintf "%s\\n" "$workspace" >> "' + bashPath(join(root, 'seen-workspaces')) + '"\nmkdir -p "$evidence/raw-sessions"\nprintf "{\\"seq\\":0}\\n" > "$evidence/raw-sessions/session.jsonl"\nprintf "{\\"schema_version\\":1,\\"status\\":\\"complete\\",\\"terminal\\":true,\\"exit_code\\":0,\\"family\\":\\"alternate\\",\\"raw_session_files\\":[\\"raw-sessions/session.jsonl\\"]}\\n" > "$evidence/terminal.json"\n')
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

test('batch launcher rejects zero-exit terminal success without nonempty raw session evidence', async () => {
  const { root, manifest } = await fixture()
  const fake = join(root, 'fake-run-case.sh')
  await writeFile(fake, '#!/usr/bin/env bash\nset -euo pipefail\nprintf "{\\"schema_version\\":1,\\"status\\":\\"complete\\",\\"terminal\\":true,\\"exit_code\\":0,\\"family\\":\\"alternate\\",\\"raw_session_files\\":[]}\\n" > "$3/terminal.json"\n')
  await chmod(fake, 0o755)
  const result = await run(BASH, [bashPath(RUN_BATCH), '1', bashPath(manifest), bashPath(join(root, 'out'))], { env: { ...process.env, RUN_CASE_COMMAND: bashPath(fake) } })
  assert.notEqual(result.code, 0)
  assert.match(result.stderr, /raw session/i)
})

test('batch launcher rejects malformed terminal JSON fail closed', async () => {
  const { root, manifest } = await fixture()
  const fake = join(root, 'fake-run-case.sh')
  await writeFile(fake, '#!/usr/bin/env bash\nset -euo pipefail\nprintf "{" > "$3/terminal.json"\n')
  await chmod(fake, 0o755)
  const result = await run(BASH, [bashPath(RUN_BATCH), '1', bashPath(manifest), bashPath(join(root, 'out'))], { env: { ...process.env, RUN_CASE_COMMAND: bashPath(fake) } })
  assert.notEqual(result.code, 0)
  assert.match(result.stderr, /terminal/i)
})

test('run_case rejects host, default, none, and non-internal networks before docker run', async () => {
  const root = await mkdtemp(join(tmpdir(), 'benchme-network-'))
  const workspace = join(root, 'workspace')
  const output = join(root, 'output')
  const prompt = join(root, 'prompt')
  await mkdir(workspace)
  await mkdir(output)
  await writeFile(prompt, 'no model')
  const fakeBin = join(root, 'bin')
  await mkdir(fakeBin)
  const calls = join(root, 'docker-calls')
  const fakeDocker = join(fakeBin, 'docker')
  await writeFile(fakeDocker, '#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "' + bashPath(calls) + '"\nif [[ "$1 $2 $3" == "network inspect --format" ]]; then printf "false\\n"; fi\n')
  const fakeChown = join(fakeBin, 'chown')
  await writeFile(fakeChown, '#!/usr/bin/env bash\nexit 0\n')
  await chmod(fakeDocker, 0o755)
  await chmod(fakeChown, 0o755)
  const env = {
    ...process.env,
    PATH: `${bashPath(fakeBin)}:${process.env.PATH}`,
    DSH_IMAGE: 'fake-image',
    DSH_PROFILE: bashPath(prompt),
    VLLM_CONTAINER: 'benchme-qwen38',
  }
  for (const network of ['host', 'bridge', 'none']) {
    const result = await run(BASH, [bashPath(join(ROOT, 'run_case.sh')), bashPath(workspace), bashPath(prompt), bashPath(output), 'fake-image', network], { env })
    assert.notEqual(result.code, 0)
  }
  const privateResult = await run(BASH, [bashPath(join(ROOT, 'run_case.sh')), bashPath(workspace), bashPath(prompt), bashPath(output), 'fake-image', 'private-net'], { env })
  assert.notEqual(privateResult.code, 0)
  const logged = await readFile(calls, 'utf8')
  assert.match(logged, /network inspect/)
  assert.doesNotMatch(logged, /network create|network connect|docker run/)
})

test('run_case records apparatus when the zero-exit container has no raw session', async () => {
  const root = await mkdtemp(join(tmpdir(), 'benchme-session-contract-'))
  const workspace = join(root, 'workspace')
  const output = join(root, 'output')
  const prompt = join(root, 'prompt')
  await mkdir(workspace)
  await mkdir(output)
  await writeFile(prompt, 'no model')
  const fakeBin = join(root, 'bin')
  await mkdir(fakeBin)
  const calls = join(root, 'docker-calls')
  const fakeDocker = join(fakeBin, 'docker')
  await writeFile(fakeDocker, '#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "' + bashPath(calls) + '"\nif [[ "$1 $2" == "network inspect" ]]; then printf "true\\n"; elif [[ "$1" == "inspect" ]]; then printf "private-net\\n"; fi\n')
  const fakeTimeout = join(fakeBin, 'timeout')
  await writeFile(fakeTimeout, '#!/usr/bin/env bash\nexit 0\n')
  const fakeChown = join(fakeBin, 'chown')
  await writeFile(fakeChown, '#!/usr/bin/env bash\nexit 0\n')
  await chmod(fakeDocker, 0o755)
  await chmod(fakeTimeout, 0o755)
  await chmod(fakeChown, 0o755)
  const env = {
    ...process.env,
    PATH: `${bashPath(fakeBin)}:${process.env.PATH}`,
    DSH_IMAGE: 'fake-image',
    DSH_PROFILE: bashPath(prompt),
    VLLM_CONTAINER: 'benchme-qwen38',
  }
  const result = await run(BASH, [bashPath(join(ROOT, 'run_case.sh')), bashPath(workspace), bashPath(prompt), bashPath(output), 'fake-image', 'private-net'], { env })
  assert.equal(result.code, 0, result.stderr)
  const terminal = JSON.parse(await readFile(join(output, 'terminal.json'), 'utf8'))
  assert.equal(terminal.status, 'apparatus')
  assert.equal(terminal.terminal, false)
  assert.deepEqual(terminal.raw_session_files, [])
  assert.doesNotMatch(await readFile(calls, 'utf8'), /docker run/)
})

test('run_case uses the pinned image for terminal finalization when host node is unavailable', async () => {
  const root = await mkdtemp(join(tmpdir(), 'benchme-node-fallback-'))
  const workspace = join(root, 'workspace')
  const output = join(root, 'output')
  const prompt = join(root, 'prompt')
  await mkdir(workspace)
  await mkdir(output)
  await writeFile(prompt, 'tripwire')
  const fakeBin = join(root, 'bin')
  await mkdir(fakeBin)
  const fakeDocker = join(fakeBin, 'docker')
  await writeFile(fakeDocker, `#!/usr/bin/env bash
set -euo pipefail
if [[ "$1 $2" == "network inspect" ]]; then printf 'true\\n'; exit 0; fi
if [[ "$1" == "inspect" ]]; then printf 'private-net\\n'; exit 0; fi
if [[ "$1" == "run" ]]; then
  host_evidence="$FAKE_EVIDENCE"
  host_sessions="$FAKE_EVIDENCE/dsh-home"
  host_script=''
  has_node=false
  previous=''
  for arg in "$@"; do
    if [[ "$previous" == '-v' && "$arg" == *':/script.mjs:ro' ]]; then host_script="\${arg%%:/script.mjs:ro}"; fi
    if [[ "$arg" == '--entrypoint' ]]; then previous='--entrypoint'; continue; fi
    if [[ "$arg" == 'OUTPUT_DIR=/evidence' ]]; then has_node=true; fi
    previous="$arg"
  done
  if [[ "$has_node" == true ]]; then
    if [[ "\${!#}" == '--input-type=module' ]]; then exit 1; fi
    OUTPUT_DIR="$host_evidence" "$REAL_NODE" "$host_script"; exit $?
  fi
  mkdir -p "$host_sessions/sessions"
  printf '{"session":true}\\n' > "$host_sessions/sessions/session.jsonl"
  exit 0
fi
exit 2
`)
  const fakeNode = join(fakeBin, 'node')
  await writeFile(fakeNode, '#!/usr/bin/env bash\nexit 127\n')
  const fakeChown = join(fakeBin, 'chown')
  await writeFile(fakeChown, '#!/usr/bin/env bash\nexit 0\n')
  await chmod(fakeDocker, 0o755)
  await chmod(fakeNode, 0o755)
  await chmod(fakeChown, 0o755)
  const env = {
    ...process.env,
    PATH: `${bashPath(fakeBin)}:${process.env.PATH}`,
    REAL_NODE: bashPath(process.execPath),
    FAKE_EVIDENCE: bashPath(output),
    DSH_IMAGE: 'pinned-image',
    DSH_PROFILE: bashPath(prompt),
    VLLM_CONTAINER: 'benchme-qwen38',
  }
  const result = await run(BASH, [bashPath(join(ROOT, 'run_case.sh')), bashPath(workspace), bashPath(prompt), bashPath(output), 'unused-image', 'private-net'], { env })
  assert.equal(result.code, 0, result.stderr + result.stdout)
  const terminal = JSON.parse(await readFile(join(output, 'terminal.json'), 'utf8'))
  assert.equal(terminal.status, 'complete', JSON.stringify(terminal))
  assert.equal(terminal.terminal, true)
  assert.deepEqual(terminal.raw_session_files, ['raw-sessions/session.jsonl'])
})

test('batch launcher uses the pinned image for JSON processing when host node is unavailable', async () => {
  const { root, manifest } = await fixture()
  const fakeBin = join(root, 'bin')
  await mkdir(fakeBin)
  const fakeNode = join(fakeBin, 'node')
  await writeFile(fakeNode, '#!/usr/bin/env bash\nexit 127\n')
  const fakeDocker = join(fakeBin, 'docker')
  await writeFile(fakeDocker, `#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" == "run" ]]; then
  has_node=false
  previous=''
  for arg in "$@"; do
    if [[ "$arg" == '--entrypoint' ]]; then previous='--entrypoint'; continue; fi
    if [[ "$previous" == '--entrypoint' && "$arg" == 'node' ]]; then has_node=true; fi
    previous="$arg"
  done
  if [[ "$has_node" == true ]]; then "$REAL_NODE" "\${!#}"; exit $?; fi
fi
exit 2
`)
  const fakeRunCase = join(root, 'fake-run-case.sh')
  await writeFile(fakeRunCase, '#!/usr/bin/env bash\nset -euo pipefail\nmkdir -p "$3/raw-sessions"\nprintf \'{"session":true}\\n\' > "$3/raw-sessions/session.jsonl"\nprintf \'{"schema_version":1,"status":"complete","terminal":true,"exit_code":0,"family":"alternate","raw_session_files":["raw-sessions/session.jsonl"]}\\n\' > "$3/terminal.json"\n')
  await chmod(fakeNode, 0o755)
  await chmod(fakeDocker, 0o755)
  await chmod(fakeRunCase, 0o755)
  const output = join(root, 'out')
  const result = await run(BASH, [bashPath(RUN_BATCH), '2', bashPath(manifest), bashPath(output)], {
    env: {
      ...process.env,
      PATH: `${bashPath(fakeBin)}:${process.env.PATH}`,
      REAL_NODE: bashPath(process.execPath),
      DSH_IMAGE: 'pinned-image',
      RUN_CASE_COMMAND: bashPath(fakeRunCase),
    },
  })
  assert.equal(result.code, 0, result.stderr + result.stdout)
  const aggregate = JSON.parse(await readFile(join(output, 'aggregate.json'), 'utf8'))
  assert.equal(aggregate.all_terminal_records, true)
  assert.equal(aggregate.cases.length, 3)
})
