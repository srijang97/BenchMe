import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import {
  BoundedReadController,
  boundedReadContractSha256,
  boundedReadSnapshotSha256,
  validateBoundedReadContract,
} from '../benchme-bounded-read-core.mjs'

const sha = (value) => createHash('sha256').update(value, 'utf8').digest('hex')

function identity(overrides = {}) {
  return {
    experiment_id: 'qwen38-task5-alternate-bounded-read-3case-v1',
    case_id: 'pending',
    capsule_sha256: 'a'.repeat(40),
    parent_sha256: 'b'.repeat(40),
    slot: 'synthetic-slot',
    prompt_sha256: 'c'.repeat(64),
    spec_sha256: 'd'.repeat(64),
    contract_sha256: '0'.repeat(64),
    controller_sha256: 'e'.repeat(64),
    profile_sha256: 'f'.repeat(64),
    ...overrides,
  }
}

function draftContract(sourceText = 'value = 1\n') {
  const sourceHash = sha(sourceText)
  const contract = {
    schema_version: 2,
    identity: identity(),
    subject: {
      text: 'Fix boundary behavior',
      sha256: sha('Fix boundary behavior'),
      provenance: { source: 'capsule_metadata', capsule_sha256: 'a'.repeat(40), field: 'subject' },
    },
    accepted_spec: {
      text: 'The value must preserve the input, even when the input is empty.',
      sha256: sha('The value must preserve the input, even when the input is empty.'),
      provenance: {
        handoff_id: 'fresh-qwen-handoff-1',
        handoff_path: 'miner/spec-handoffs/fresh-qwen-handoff-1.json',
        handoff_sha256: '1'.repeat(64),
        provider: 'qwen',
        task6_importable: false,
      },
    },
    source_paths: ['src/target.py'],
    target_paths: ['src/target.py'],
    target_line_counts: { 'src/target.py': 1 },
    source_file_sha256: { 'src/target.py': sourceHash },
    changed_region_coordinates: [{ path: 'src/target.py', start_line: 1, end_line: 1 }],
  }
  contract.identity.spec_sha256 = contract.accepted_spec.sha256
  contract.identity.contract_sha256 = boundedReadContractSha256(contract)
  contract.identity.case_id = [
    contract.identity.experiment_id,
    contract.identity.slot,
    contract.identity.capsule_sha256,
    contract.identity.parent_sha256,
    contract.identity.prompt_sha256,
    contract.identity.spec_sha256,
    contract.identity.contract_sha256,
    contract.identity.controller_sha256,
    contract.identity.profile_sha256,
  ].join(':')
  return contract
}

async function opened(sourceText = 'value = 1\n') {
  const root = await mkdtemp(join(tmpdir(), 'benchme-bounded-read-round1-'))
  await mkdir(join(root, 'src'), { recursive: true })
  await writeFile(join(root, 'src', 'target.py'), sourceText)
  const contract = draftContract(sourceText)
  return { root, contract }
}

test('review-round1 contract requires identity, provenance, source hashes, and exact terminal identity', () => {
  const contract = draftContract()
  assert.deepEqual(validateBoundedReadContract(contract, { requireFinalIdentity: true }), contract)
  assert.throws(() => validateBoundedReadContract({ ...contract, changed_region_excerpts: [] }), /schema/i)
  assert.throws(() => validateBoundedReadContract({ ...contract, accepted_spec: { ...contract.accepted_spec, provenance: { ...contract.accepted_spec.provenance, task6_importable: true } } }), /fresh|Qwen|import/i)
  assert.throws(() => validateBoundedReadContract({ ...contract, accepted_spec: { ...contract.accepted_spec, provenance: { ...contract.accepted_spec.provenance, handoff_path: 'oracle.json' } } }), /path|forbidden/i)
  assert.throws(() => validateBoundedReadContract({ ...contract, source_paths: ['src/reference_diff.json'] }), /path|forbidden/i)
  assert.throws(() => validateBoundedReadContract({ ...contract, source_file_sha256: { 'src/target.py': '0'.repeat(64) } }), /contract|hash/i)
})

test('review-round1 rejects tampered or non-enclosing source coordinates without scanning prose', async () => {
  const { root, contract } = await opened()
  try {
    const legitimate = JSON.parse(JSON.stringify(contract))
    legitimate.accepted_spec.text = 'The prose may mention a fix, test, oracle, or reference without becoming a path.'
    legitimate.accepted_spec.sha256 = sha(legitimate.accepted_spec.text)
    legitimate.identity.spec_sha256 = legitimate.accepted_spec.sha256
    legitimate.identity.contract_sha256 = boundedReadContractSha256(legitimate)
    assert.equal(validateBoundedReadContract(legitimate, { requireFinalIdentity: false }).accepted_spec.text.includes('oracle'), true)
    await assert.rejects(BoundedReadController.open(root, {
      ...contract,
      changed_region_coordinates: [{ path: 'src/target.py', start_line: 2, end_line: 2 }],
    }), /contract|region|line|enclos/i)
  } finally {
    await rm(root, { recursive: true, force: true })
  }
})

test('review-round1 uses overlapping anchors, rejects no-op edits, serializes tools, and locks terminal state', async () => {
  const { root, contract } = await opened('ababa\n')
  try {
    const controller = await BoundedReadController.open(root, { ...contract, target_line_counts: { 'src/target.py': 1 } })
    await assert.rejects(controller.sourceEdit({ path: 'src/target.py', old_text: 'aba', new_text: 'xxx' }), /exactly once|anchor/i)
    await assert.rejects(controller.sourceEdit({ path: 'src/target.py', old_text: 'ababa', new_text: 'ababa' }), /no-op|same/i)
    const first = controller.sourceEdit({ path: 'src/target.py', old_text: 'ababa', new_text: 'value' })
    const second = controller.sourceView({ path: 'src/target.py', start_line: 1, end_line: 1 })
    const [receipt] = await Promise.all([first, second])
    assert.equal(receipt.status, 'applied')
    const finished = await controller.finishEdit({ concludeTurn() {} })
    assert.equal(finished.bounded_read_snapshot.counters.edit_count, 1)
    await assert.rejects(controller.sourceView({ path: 'src/target.py', start_line: 1, end_line: 1 }), /terminal|finished/i)
    await assert.rejects(controller.finishEdit({ concludeTurn() {} }), /terminal|once|finished/i)
  } finally {
    await rm(root, { recursive: true, force: true })
  }
})

test('review-round1 terminal snapshot is hashed, contract-bound, and counts exact rendered UTF-8 result bytes', async () => {
  const { root, contract } = await opened()
  try {
    const controller = await BoundedReadController.open(root, contract)
    const receipt = await controller.sourceEdit({ path: 'src/target.py', old_text: 'value = 1', new_text: 'value = 2' })
    const finished = await controller.finishEdit({ concludeTurn() {} })
    const snapshot = finished.bounded_read_snapshot
    assert.equal(snapshot.schema_version, 1)
    assert.equal(snapshot.contract_sha256, contract.identity.contract_sha256)
    assert.equal(snapshot.session_id, contract.identity.case_id)
    assert.equal(snapshot.snapshot_sha256, boundedReadSnapshotSha256(snapshot))
    assert.equal(snapshot.counters.tool_result_bytes, finished.telemetry.tool_result_bytes)
    assert.equal(finished.telemetry.tool_result_bytes, Buffer.byteLength(JSON.stringify(receipt), 'utf8') + Buffer.byteLength(JSON.stringify(finished), 'utf8'))
    for (const field of ['search_matches', 'truncated_results', 'tool_result_bytes', 'assistant_chunks', 'read_calls', 'read_lines', 'read_chars', 'edit_count', 'finish_count']) {
      assert.ok(Object.hasOwn(snapshot.counters, field), field)
    }
  } finally {
    await rm(root, { recursive: true, force: true })
  }
})
