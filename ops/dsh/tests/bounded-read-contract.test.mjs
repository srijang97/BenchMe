import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, mkdir, readFile, writeFile, symlink, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createHash } from 'node:crypto'

import {
  BOUNDED_READ_LIMITS,
  BoundedReadController,
  boundedReadCaseId,
  boundedReadContractSha256,
  validateBoundedReadContract,
} from '../benchme-bounded-read-core.mjs'

const sha = (value) => createHash('sha256').update(value, 'utf8').digest('hex')

async function fixture(files, overrides = {}) {
  const root = await mkdtemp(join(tmpdir(), 'benchme-bounded-read-'))
  for (const [relative, content] of Object.entries(files)) {
    const target = join(root, ...relative.split('/'))
    await mkdir(join(target, '..'), { recursive: true })
    await writeFile(target, content)
  }
  const subject = 'Fix bounded source behavior'
  const spec = 'The value must preserve its input.'
  const sourcePaths = Object.keys(files)
  const contract = {
    schema_version: 2,
    identity: {
      experiment_id: 'qwen38-task5-alternate-bounded-read-3case-v1',
      case_id: 'pending',
      capsule_sha256: 'a'.repeat(40),
      parent_sha256: 'b'.repeat(40),
      slot: 'synthetic-slot',
      prompt_sha256: 'c'.repeat(64),
      spec_sha256: sha(spec),
      contract_sha256: '0'.repeat(64),
      controller_sha256: 'e'.repeat(64),
      profile_sha256: 'f'.repeat(64),
    },
    subject: {
      text: subject,
      sha256: sha(subject),
      provenance: { source: 'capsule_metadata', capsule_sha256: 'a'.repeat(40), field: 'subject' },
    },
    accepted_spec: {
      text: spec,
      sha256: sha(spec),
      provenance: {
        handoff_id: 'fresh-qwen-handoff-1',
        handoff_path: 'miner/spec-handoffs/fresh-qwen-handoff-1.json',
        handoff_sha256: '1'.repeat(64),
        provider: 'qwen',
        task6_importable: false,
      },
    },
    source_paths: sourcePaths,
    target_paths: [sourcePaths[0]],
    target_line_counts: Object.fromEntries(Object.entries(files).map(([path, content]) => [
      path,
      content.split(/\r?\n/).at(-1) === '' ? content.split(/\r?\n/).length - 1 : content.split(/\r?\n/).length,
    ])),
    source_file_sha256: Object.fromEntries(Object.entries(files).map(([path, content]) => [path, sha(content)])),
    changed_region_coordinates: [{ path: sourcePaths[0], start_line: 1, end_line: 1 }],
    ...overrides,
  }
  contract.identity.contract_sha256 = boundedReadContractSha256(contract)
  contract.identity.case_id = boundedReadCaseId(contract.identity)
  return { root, contract }
}

test('bounded-read contract freezes exact schema, allowlists, and fixed caps', () => {
  const contract = {
    schema_version: 2,
    identity: {
      experiment_id: 'qwen38-task5-alternate-bounded-read-3case-v1', case_id: 'pending',
      capsule_sha256: 'a'.repeat(40), parent_sha256: 'b'.repeat(40), slot: 'synthetic-slot',
      prompt_sha256: 'c'.repeat(64), spec_sha256: sha('spec'), contract_sha256: '0'.repeat(64),
      controller_sha256: 'e'.repeat(64), profile_sha256: 'f'.repeat(64),
    },
    subject: { text: 'subject', sha256: sha('subject'), provenance: { source: 'capsule_metadata', capsule_sha256: 'a'.repeat(40), field: 'subject' } },
    accepted_spec: { text: 'spec', sha256: sha('spec'), provenance: { handoff_id: 'handoff', handoff_path: 'miner/spec-handoffs/handoff.json', handoff_sha256: '1'.repeat(64), provider: 'qwen', task6_importable: false } },
    source_paths: ['src/target.py', 'src/helper.py'],
    target_paths: ['src/target.py'],
    target_line_counts: { 'src/target.py': 2, 'src/helper.py': 1 },
    source_file_sha256: { 'src/target.py': sha('x = 1\ny = 2\n'), 'src/helper.py': sha('z = 3\n') },
    changed_region_coordinates: [{ path: 'src/target.py', start_line: 1, end_line: 1 }],
  }
  assert.deepEqual(validateBoundedReadContract(contract), contract)
  assert.deepEqual(BOUNDED_READ_LIMITS, {
    maxSearchMatches: 40,
    maxSearchMatchesPerSession: 40,
    maxViewLines: 200,
    maxReturnedLines: 800,
    maxReturnedChars: 40000,
  })
  assert.throws(() => validateBoundedReadContract({ ...contract, target_paths: ['../escape.py'] }), /path/i)
  assert.throws(() => validateBoundedReadContract({ ...contract, source_paths: ['tests/test_x.py'] }), /path/i)
  assert.throws(() => validateBoundedReadContract({ ...contract, target_line_counts: { 'src/target.py': 0, 'src/helper.py': 1 } }), /positive/i)
})

test('fresh v3 alternate identity is accepted after preprovider retirement', () => {
  const contract = {
    schema_version: 2,
    identity: {
      experiment_id: 'qwen38-task5-alternate-bounded-read-3case-v3', case_id: 'pending',
      capsule_sha256: 'a'.repeat(40), parent_sha256: 'b'.repeat(40), slot: 'synthetic-slot',
      prompt_sha256: 'c'.repeat(64), spec_sha256: sha('spec'), contract_sha256: '0'.repeat(64),
      controller_sha256: 'e'.repeat(64), profile_sha256: 'f'.repeat(64),
    },
    subject: { text: 'subject', sha256: sha('subject'), provenance: { source: 'capsule_metadata', capsule_sha256: 'a'.repeat(40), field: 'subject' } },
    accepted_spec: { text: 'spec', sha256: sha('spec'), provenance: { handoff_id: 'handoff', handoff_path: 'miner/spec-handoffs/handoff.json', handoff_sha256: '1'.repeat(64), provider: 'qwen', task6_importable: false } },
    source_paths: ['src/target.py'], target_paths: ['src/target.py'],
    target_line_counts: { 'src/target.py': 1 }, source_file_sha256: { 'src/target.py': sha('x = 1\n') },
    changed_region_coordinates: [{ path: 'src/target.py', start_line: 1, end_line: 1 }],
  }
  contract.identity.contract_sha256 = boundedReadContractSha256(contract)
  contract.identity.case_id = boundedReadCaseId(contract.identity)

  assert.doesNotThrow(() => validateBoundedReadContract(contract))
})

test('source_view caps each call and the cumulative returned source budget explicitly', async () => {
  const lines = Array.from({ length: 1000 }, (_, index) => `line ${index + 1}`)
  const { root, contract } = await fixture({ 'src/target.py': `${lines.join('\n')}\n` })
  try {
    const controller = await BoundedReadController.open(root, contract)
    const first = await controller.sourceView({ path: 'src/target.py', start_line: 1, end_line: 300 })
    assert.equal(first.lines.length, 200)
    assert.equal(first.truncated, true)
    assert.equal(first.truncation_reason, 'per_call_line_cap')
    const second = await controller.sourceView({ path: 'src/target.py', start_line: 201, end_line: 400 })
    assert.equal(second.lines.length, 200)
    assert.equal(second.truncated, false)
    const third = await controller.sourceView({ path: 'src/target.py', start_line: 401, end_line: 600 })
    assert.equal(third.lines.length, 200)
    assert.equal(third.truncated, false)
    const fourth = await controller.sourceView({ path: 'src/target.py', start_line: 601, end_line: 800 })
    assert.equal(fourth.lines.length, 200)
    assert.equal(fourth.truncated, false)
    const blocked = await controller.sourceView({ path: 'src/target.py', start_line: 801, end_line: 900 })
    assert.equal(blocked.lines.length, 0)
    assert.equal(blocked.truncated, true)
    assert.equal(blocked.truncation_reason, 'session_line_cap')
    assert.equal(controller.telemetry().read_lines, 800)
  } finally {
    await rm(root, { recursive: true, force: true })
  }
})

test('source search caps matches per result and session and counts returned source', async () => {
  const content = Array.from({ length: 60 }, (_, index) => `needle ${index + 1}`).join('\n') + '\n'
  const { root, contract } = await fixture({ 'src/target.py': content })
  try {
    const controller = await BoundedReadController.open(root, contract)
    const first = await controller.sourceSearch({ query: 'needle' })
    assert.equal(first.matches.length, 40)
    assert.equal(first.truncated, true)
    assert.equal(first.truncation_reason, 'search_match_cap')
    const second = await controller.sourceSearch({ query: 'needle' })
    assert.equal(second.matches.length, 0)
    assert.equal(second.truncated, true)
    assert.equal(second.truncation_reason, 'session_search_match_cap')
    assert.equal(controller.telemetry().search_matches, 40)
    assert.equal(controller.telemetry().read_calls, 2)
  } finally {
    await rm(root, { recursive: true, force: true })
  }
})

test('source budget also caps characters and marks truncation', async () => {
  const line = 'x'.repeat(200)
  const content = Array.from({ length: 300 }, () => line).join('\n') + '\n'
  const { root, contract } = await fixture({ 'src/target.py': content })
  try {
    const controller = await BoundedReadController.open(root, contract)
    const result = await controller.sourceView({ path: 'src/target.py', start_line: 1, end_line: 300 })
    assert.equal(result.lines.length, 200)
    assert.equal(result.truncated, true)
    assert.equal(result.truncation_reason, 'per_call_line_cap')
    const next = await controller.sourceView({ path: 'src/target.py', start_line: 201, end_line: 300 })
    assert.equal(next.lines.length, 0)
    assert.equal(next.truncated, true)
    assert.equal(next.truncation_reason, 'session_char_cap')
    assert.ok(controller.telemetry().read_chars <= 40000)
  } finally {
    await rm(root, { recursive: true, force: true })
  }
})

test('path safety rejects traversal, absolute paths, symlinks, and non-allowlisted edits', async () => {
  const { root, contract } = await fixture({ 'src/target.py': 'value = 1\n', 'src/other.py': 'value = 2\n' })
  try {
    try {
      await symlink(join(root, 'src', 'target.py'), join(root, 'src', 'link.py'))
    } catch (error) {
      if (error.code === 'EPERM') return
      throw error
    }
    const controller = await BoundedReadController.open(root, contract)
    for (const args of [
      { path: '../src/target.py', start_line: 1, end_line: 1 },
      { path: '/etc/passwd', start_line: 1, end_line: 1 },
      { path: 'src/link.py', start_line: 1, end_line: 1 },
    ]) {
      await assert.rejects(controller.sourceView(args), /path|symlink/i)
    }
    await assert.rejects(controller.sourceEdit({ path: 'src/other.py', old_text: 'value = 2', new_text: 'value = 3' }), /allowlist/i)
  } finally {
    await rm(root, { recursive: true, force: true })
  }
})

test('source_edit is exact, atomic, compact, and finish_edit records only a receipt', async () => {
  const { root, contract } = await fixture({ 'src/target.py': 'value = 1\n' })
  try {
    const controller = await BoundedReadController.open(root, contract)
    const receipt = await controller.sourceEdit({ path: 'src/target.py', old_text: 'value = 1', new_text: 'value = 2' })
    assert.deepEqual(Object.keys(receipt).sort(), ['bytes_written', 'edit_count', 'new_sha256', 'occurrences', 'path', 'status'])
    assert.equal(receipt.status, 'applied')
    assert.equal(await readFile(join(root, 'src', 'target.py'), 'utf8'), 'value = 2\n')
    await assert.rejects(controller.sourceEdit({ path: 'src/target.py', old_text: 'value = 1', new_text: 'value = 3' }), /exactly once|anchor/i)
    let conclusions = 0
    const finished = await controller.finishEdit({ concludeTurn() { conclusions += 1 } })
    assert.equal(conclusions, 1)
    assert.equal(finished.status, 'finished')
    assert.equal(finished.telemetry.edit_count, 1)
    assert.equal(finished.telemetry.finish_count, 1)
    assert.equal(typeof finished.telemetry.tool_result_bytes, 'number')
    assert.equal(finished.receipt, 'compact')
    await assert.rejects(controller.finishEdit({ concludeTurn() {} }), /once|finished|terminal/i)
  } finally {
    await rm(root, { recursive: true, force: true })
  }
})

test('bounded profile disables model-facing shell/editor/filesystem surfaces and exposes only four tools', async () => {
  const { readFile } = await import('node:fs/promises')
  const { join } = await import('node:path')
  const root = join(fileURLToPath(new URL('.', import.meta.url)), '..')
  const profile = await readFile(join(root, 'benchme.cordis.bounded-read.patch.yml'), 'utf8')
  assert.match(profile, /tool-bash\n  disabled: true/)
  assert.match(profile, /tool-str-replace-editor\n  disabled: true/)
  assert.match(profile, /tool-fs\n  disabled: true/)
  assert.match(profile, /tool-fs-search\n  disabled: true/)
  assert.match(profile, /code-runtime\n  disabled: true/)
  for (const tool of ['source_search', 'source_view', 'source_edit', 'finish_edit']) assert.match(profile, new RegExp(tool))
  for (const forbidden of ['shell', 'str_replace_editor', 'python', 'pytest', 'Git', 'network']) assert.match(profile, new RegExp(forbidden, 'i'))
})

test('bounded plugin registers only the four bounded-read tools and a terminal limiter', async () => {
  const { readFile } = await import('node:fs/promises')
  const { join } = await import('node:path')
  const root = join(fileURLToPath(new URL('.', import.meta.url)), '..')
  const plugin = await readFile(join(root, 'benchme-budget-plugin.mjs'), 'utf8')
  for (const tool of ['source_search', 'source_view', 'source_edit', 'finish_edit']) assert.match(plugin, new RegExp(`name: '${tool}'`))
  assert.match(plugin, /boundedRead: true|config\.boundedRead/)
  assert.doesNotMatch(plugin, /name: '(?:bash|shell|str_replace_editor|fs|fs_search|python|pytest)'/)
  assert.match(plugin, /createPreStepLimiter\(config\.maxSteps\)/)
})

test('bounded output schemas use the pinned DSH oneOf form for nullable values', async () => {
  const { readFile } = await import('node:fs/promises')
  const { join } = await import('node:path')
  const root = join(fileURLToPath(new URL('.', import.meta.url)), '..')
  const plugin = await readFile(join(root, 'benchme-budget-plugin.mjs'), 'utf8')
  assert.match(plugin, /oneOf: \[\{ type: 'string' \}, \{ type: 'null' \}\]/)
  assert.doesNotMatch(plugin, /type: \['string', 'null'\]/)
  assert.match(plugin, /telemetry:\s*\{\s*type: 'object',\s*additionalProperties: false/)
  for (const field of ['read_calls', 'read_lines', 'read_chars', 'edit_count', 'finish_count', 'tool_result_bytes']) {
    assert.match(plugin, new RegExp(`${field}: \\{ type: 'integer' \\}`))
  }
})
