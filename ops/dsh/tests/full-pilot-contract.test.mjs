import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFile } from 'node:fs/promises'
import { mkdtemp, mkdir, writeFile, readFile as readFileBytes } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const dshRoot = root

test('standard full-pilot profile has the named envelope and tool surface', async () => {
  const profile = await readFile(join(root, 'benchme.cordis.full-pilot.patch.yml'), 'utf8')
  for (const required of ['maxSteps: 32', 'maxTokens: 16384', 'timeoutSeconds: 1800', 'session-persistence-jsonl', 'compression: none', 'tool-bash\n  disabled: false', 'tool-str-replace-editor\n  disabled: false', 'llm-retry\n  disabled: true', 'tool-jobs\n  disabled: true']) assert.ok(profile.includes(required), `missing profile contract: ${required}`)
})

test('standard launchers are separate and use jobs 1, 2, or 4', async () => {
  const caseScript = await readFile(join(root, 'run_case_standard.sh'), 'utf8')
  const batchScript = await readFile(join(root, 'run_batch_standard.sh'), 'utf8')
  assert.match(caseScript, /1800|timeout/)
  assert.match(caseScript, /benchme\.cordis\.full-pilot\.patch\.yml/)
  assert.match(batchScript, /jobs must be one of 1, 2, or 4/)
  assert.match(batchScript, /run_case_standard\.sh/)
  assert.match(batchScript, /bash \"\$run_case_command\"/)
  assert.match(caseScript, /EXPECTED_DSH_IMAGE_DIGEST/)
  assert.match(caseScript, /network inspect/)
  assert.match(caseScript, /vllm_networks/)
  assert.match(caseScript, /sudo -n docker/)
  assert.match(caseScript, /--tmpfs \/tmp:/)
  assert.match(caseScript, /benchme-bounded-read-core\.mjs/)
  assert.match(caseScript, /BENCHME_LOCAL_VLLM_NOAUTH=benchme-local-vllm-noauth/)
  assert.match(batchScript, /duplicate case_id/)
  assert.match(batchScript, /aggregate\.json/)
  assert.doesNotMatch(batchScript, /node --input-type=module/)
  assert.match(batchScript, /python3/)
  const plugin = await readFile(join(root, 'benchme-budget-plugin.mjs'), 'utf8')
  assert.match(plugin, /finish_semantic_edit/)
})

const fakeDocker = String.raw`#!/usr/bin/env bash
set -eu
case "$1" in
  info) exit 0 ;;
  network) printf 'true\n'; exit 0 ;;
  inspect) printf 'net\n'; exit 0 ;;
  run)
    workspace=''; evidence=''
    for arg in "$@"; do
      case "$arg" in
        *:/workspace:rw) workspace="\${arg%:/workspace:rw}" ;;
        *:/evidence:rw) evidence="\${arg%:/evidence:rw}" ;;
      esac
    done
    mkdir -p "$evidence/dsh-home/sessions"
    case "\${FAKE_MODE:-alternate}" in
      alternate)
        printf 'mutant\n' > "$workspace/src/a.py"
        printf '%s\n' '{"type":"tool/call","data":{"name":"finish_edit","arguments":"{}"}}' > "$evidence/dsh-home/sessions/session.jsonl" ;;
      semantic-valid)
        printf 'mutant\n' > "$workspace/src/a.py"
        printf '%s\n' '{"type":"tool/call","data":{"name":"finish_semantic_edit","arguments":"{\"why_wrong\":\"w\",\"distinguishing_input\":\"i\",\"confidence\":\"high\"}"}}' > "$evidence/dsh-home/sessions/session.jsonl" ;;
      semantic-gold)
        printf '%s\n' '{"type":"tool/call","data":{"name":"finish_semantic_edit","arguments":"{\"why_wrong\":\"w\",\"distinguishing_input\":\"i\",\"confidence\":\"high\"}"}}' > "$evidence/dsh-home/sessions/session.jsonl" ;;
      semantic-buggy)
        printf 'buggy\n' > "$workspace/src/a.py"
        printf '%s\n' '{"type":"tool/call","data":{"name":"finish_semantic_edit","arguments":"{\"why_wrong\":\"w\",\"distinguishing_input\":\"i\",\"confidence\":\"high\"}"}}' > "$evidence/dsh-home/sessions/session.jsonl" ;;
      semantic-missing)
        printf 'mutant\n' > "$workspace/src/a.py"
        printf '%s\n' '{"type":"tool/call","data":{"name":"Bash","arguments":"{}"}}' > "$evidence/dsh-home/sessions/session.jsonl" ;;
      semantic-duplicate)
        printf 'mutant\n' > "$workspace/src/a.py"
        printf '%s\n%s\n' '{"type":"tool/call","data":{"name":"finish_semantic_edit","arguments":"{\"why_wrong\":\"w\",\"distinguishing_input\":\"i\",\"confidence\":\"high\"}"}}' '{"type":"tool/call","data":{"name":"finish_semantic_edit","arguments":"{\"why_wrong\":\"w2\",\"distinguishing_input\":\"i2\",\"confidence\":\"low\"}"}}' > "$evidence/dsh-home/sessions/session.jsonl" ;;
      semantic-invalid)
        printf 'mutant\n' > "$workspace/src/a.py"
        printf '%s\n' '{"type":"tool/call","data":{"name":"finish_semantic_edit","arguments":"{\"why_wrong\":\"w\",\"distinguishing_input\":\"i\",\"confidence\":\"invalid\"}"}}' > "$evidence/dsh-home/sessions/session.jsonl" ;;
      semantic-hidden)
        printf 'mutant\n' > "$workspace/src/a.py"
        printf 'secret\n' > "$workspace/.env"
        printf '%s\n' '{"type":"tool/call","data":{"name":"finish_semantic_edit","arguments":"{\"why_wrong\":\"w\",\"distinguishing_input\":\"i\",\"confidence\":\"high\"}"}}' > "$evidence/dsh-home/sessions/session.jsonl" ;;
      *) exit 3 ;;
    esac
    exit 0 ;;
esac
exit 2
`.replaceAll('\\${', '${')

async function writeExecutableFixture(rootDir) {
  const bin = join(rootDir, 'bin'); await mkdir(bin)
  await writeFile(join(bin, 'docker'), fakeDocker)
  await writeFile(join(bin, 'timeout'), '#!/usr/bin/env bash\nset -eu\nshift 2\nexec "$@"\n')
  await writeFile(join(bin, 'chown'), '#!/usr/bin/env bash\nexit 0\n')
  return bin
}

async function writeCaseFixture(rootDir, { initial = 'gold\n', family = 'alternate', mode = 'alternate' } = {}) {
  const workspace = join(rootDir, 'workspace'); await mkdir(join(workspace, 'src'), { recursive: true }); await writeFile(join(workspace, 'src/a.py'), initial)
  const prompt = join(rootDir, 'prompt.txt'); await writeFile(prompt, 'prompt\n')
  const allow = join(rootDir, 'allowlist.txt'); await writeFile(allow, 'src/a.py\n')
  const patch = join(rootDir, 'reference.patch'); await writeFile(patch, 'reference patch\n')
  return { workspace, prompt, allow, patch, mode, family }
}

function treeHash(files) {
  return createHash('sha256').update(files.sort().map(([path, bytes]) => `${path}\0${bytes}`).join('')).digest('hex')
}

test('batch executable fixture invokes the real case launcher through Git Bash path translation', async () => {
  const bash = 'C:/Program Files/Git/bin/bash.exe'
  const fixtureRoot = await mkdtemp(join(tmpdir(), 'dsh-full-'))
  const linux = (p) => `/c/${p.replaceAll('\\', '/').replace(/^C:\//i, '')}`
  const bin = await writeExecutableFixture(fixtureRoot)
  const fixture = await writeCaseFixture(fixtureRoot, { initial: 'old\n' })
  const allowHash = createHash('sha256').update(await readFileBytes(fixture.allow)).digest('hex')
  const manifest = join(fixtureRoot, 'manifest.jsonl'); await writeFile(manifest, JSON.stringify({case_id:'case-1',workspace:linux(fixture.workspace),prompt_file:linux(fixture.prompt),allowlist_file:linux(fixture.allow),allowlist_sha256:allowHash,network_name:'net',image:'image@sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3',gold_tree_sha256:null})+'\n')
  const out = join(fixtureRoot, 'out')
  const result = spawnSync(bash, [join(dshRoot, 'run_batch_standard.sh'), '1', linux(manifest), linux(out)], { encoding:'utf8', env:{...process.env, PATH:`${linux(bin)}:${process.env.PATH}`, BENCHME_APPROVED_ROOTS:linux(fixtureRoot), RUN_CASE_COMMAND:linux(join(dshRoot, 'run_case_standard.sh')), DSH_IMAGE:'image@sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3'}})
  assert.equal(result.status, 0, result.stderr)
  const aggregate = JSON.parse(await readFile(join(out, 'aggregate.json'), 'utf8')); assert.equal(aggregate.cases[0].case_id, 'case-1')
  const patchPath = join(out, 'cases', '0000', 'evidence', 'authoritative.patch')
  const patch = await readFile(patchPath, 'utf8')
  assert.match(patch, /^diff -ruN before-source\/src\/a\.py after-source\/src\/a\.py$/m)
  assert.match(patch, /^--- before-source\/src\/a\.py\t/m)
  assert.match(patch, /^\+\+\+ after-source\/src\/a\.py\t/m)
  assert.doesNotMatch(patch, /\/opt\/benchme\/|\/workspace\//)
  const applyRoot = join(fixtureRoot, 'apply-check')
  await mkdir(join(applyRoot, 'src'), { recursive: true })
  await writeFile(join(applyRoot, 'src', 'a.py'), 'old\n')
  for (const args of [
    ['init', '--quiet'],
    ['config', 'core.autocrlf', 'false'],
    ['config', 'user.email', 'benchme@example.invalid'],
    ['config', 'user.name', 'BenchMe Test'],
    ['add', 'src/a.py'],
    ['commit', '--quiet', '-m', 'fixture'],
  ]) {
    const git = spawnSync('git', ['-C', applyRoot, ...args], { encoding: 'utf8' })
    assert.equal(git.status, 0, git.stderr)
  }
  const apply = spawnSync('git', ['-C', applyRoot, 'apply', '--3way', patchPath], { encoding: 'utf8' })
  assert.equal(apply.status, 0, apply.stderr)
  assert.equal(await readFile(join(applyRoot, 'src', 'a.py'), 'utf8'), 'mutant\n')
})

test('semantic case finalization requires one claim and rejects canonical trees', async () => {
  const bash = 'C:/Program Files/Git/bin/bash.exe'
  const linux = (p) => `/c/${p.replaceAll('\\', '/').replace(/^C:\//i, '')}`
  const script = join(dshRoot, 'run_case_standard.sh')
  const image = 'image@sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3'
  const scenarios = [
    ['semantic-valid', 'gold\n', 0],
    ['semantic-gold', 'gold\n', 2],
    ['semantic-buggy', 'gold\n', 2],
    ['semantic-missing', 'gold\n', 2],
    ['semantic-duplicate', 'gold\n', 2],
    ['semantic-invalid', 'gold\n', 2],
    ['semantic-hidden', 'gold\n', 2],
    ['semantic-valid', 'buggy\n', 2],
  ]
  for (const [mode, initial, expected] of scenarios) {
    const fixtureRoot = await mkdtemp(join(tmpdir(), 'dsh-semantic-'))
    const bin = await writeExecutableFixture(fixtureRoot)
    const fixture = await writeCaseFixture(fixtureRoot, { initial, family: 'semantic', mode })
    const gold = [['src/a.py', 'gold\n']]
    const buggy = [['src/a.py', 'buggy\n']]
    const patchHash = createHash('sha256').update(await readFileBytes(fixture.patch)).digest('hex')
    const env = {
      ...process.env,
      PATH: `${linux(bin)}:${process.env.PATH}`,
      DSH_FAMILY: 'semantic',
      DSH_IMAGE: image,
      DSH_ALLOWLIST_SHA256: createHash('sha256').update(await readFileBytes(fixture.allow)).digest('hex'),
      DSH_BUGGY_TREE_SHA256: treeHash(buggy),
      DSH_GOLD_TREE_SHA256: treeHash(gold),
      DSH_REFERENCE_PATCH_FILE: linux(fixture.patch),
      DSH_REFERENCE_PATCH_SHA256: patchHash,
      FAKE_MODE: mode,
    }
    const evidence = join(fixtureRoot, 'evidence')
    const result = spawnSync(bash, [linux(script), linux(fixture.workspace), linux(fixture.prompt), linux(evidence), image, 'net', linux(fixture.allow)], { encoding:'utf8', env })
    assert.equal(result.status, expected, `${mode}: ${result.stderr}`)
    assert.ok(await readFile(join(evidence, 'terminal.json'), 'utf8'))
    const terminal = JSON.parse(await readFile(join(evidence, 'terminal.json'), 'utf8'))
    assert.equal(terminal.exit_code, expected)
    if (expected === 0) assert.equal(terminal.claim.confidence, 'high')
    else assert.equal(terminal.status, 'apparatus')
  }
})

test('semantic source identity uses canonical relative-path ordering for file-directory stem collisions', async () => {
  const bash = 'C:/Program Files/Git/bin/bash.exe'
  const linux = (p) => `/c/${p.replaceAll('\\', '/').replace(/^C:\//i, '')}`
  const fixtureRoot = await mkdtemp(join(tmpdir(), 'dsh-semantic-order-'))
  const bin = await writeExecutableFixture(fixtureRoot)
  const fixture = await writeCaseFixture(fixtureRoot, { initial: 'gold\n', family: 'semantic', mode: 'semantic-valid' })
  await writeFile(join(fixture.workspace, 'alpha.py'), 'top\n')
  await mkdir(join(fixture.workspace, 'alpha'))
  await writeFile(join(fixture.workspace, 'alpha/z.py'), 'nested\n')
  const goldHash = 'b7e109349ad305e2e1db492aa4b490441488f814a8a2e9a5d0f68d9ce47351eb'
  const buggyHash = '1c91c42c9e788e013bde4f4648ae108812f953fe30676d84da63a7a54ad8dadd'
  const patchHash = createHash('sha256').update(await readFileBytes(fixture.patch)).digest('hex')
  const image = 'image@sha256:c3304cfddd2cd6e9d9598ebd20f3876cfcb7890881ef8d13cf542b06668e7be3'
  const evidence = join(fixtureRoot, 'evidence')
  const result = spawnSync(
    bash,
    [linux(join(dshRoot, 'run_case_standard.sh')), linux(fixture.workspace), linux(fixture.prompt), linux(evidence), image, 'net', linux(fixture.allow)],
    {
      encoding: 'utf8',
      env: {
        ...process.env,
        PATH: `${linux(bin)}:${process.env.PATH}`,
        DSH_FAMILY: 'semantic',
        DSH_IMAGE: image,
        DSH_ALLOWLIST_SHA256: createHash('sha256').update(await readFileBytes(fixture.allow)).digest('hex'),
        DSH_BUGGY_TREE_SHA256: buggyHash,
        DSH_GOLD_TREE_SHA256: goldHash,
        DSH_REFERENCE_PATCH_FILE: linux(fixture.patch),
        DSH_REFERENCE_PATCH_SHA256: patchHash,
        FAKE_MODE: 'semantic-valid',
      },
    },
  )
  assert.equal(result.status, 0, result.stderr)
  const terminal = JSON.parse(await readFile(join(evidence, 'terminal.json'), 'utf8'))
  assert.equal(terminal.before_tree_sha256, goldHash)
  assert.equal(terminal.status, 'complete')
})
