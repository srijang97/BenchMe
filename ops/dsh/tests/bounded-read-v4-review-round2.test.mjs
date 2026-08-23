import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'

import {
  boundedReadContractSha256,
  validateBoundedReadContract,
} from '../benchme-bounded-read-core.mjs'

const sha = (value) => createHash('sha256').update(value, 'utf8').digest('hex')
const SPEC = 'The observable value is preserved.'

function v4Contract() {
  const handoff = {
    provider: 'qwen', task6_importable: false, spec: SPEC, unclear: false, leaked: false,
    leak_lint_version: 'spec-leak-lint-v2', leak_lint_sha256: '876358ae3b51cf75c06b283c8e86bbdc5de2c1e8f8aa713064c40321d40a7a3a',
    context_version: 'bounded-spec-context-v4', context_sha256: '2'.repeat(64),
    spec_prompt_sha256: '7'.repeat(64), dsh_task_prompt_sha256: '0'.repeat(64),
    spec_sha256: sha(SPEC), source_diff_sha256: '3'.repeat(64), freeze_sha256: '4'.repeat(64),
    provenance_sha256: '5'.repeat(64), raw_attempt_sha256: '6'.repeat(64),
    capsule_sha256: 'a'.repeat(40), parent_sha256: 'b'.repeat(40), child_sha256: 'a'.repeat(40),
    source_paths: ['pkg/target.py'], parent_file_sha256: { 'pkg/target.py': sha('value = 1\n') }, child_file_sha256: { 'pkg/target.py': sha('value = 2\n') },
    terminal: true, attempt_count: 1, retry_count: 0,
  }
  const identity = {
    experiment_id: 'qwen38-task5-alternate-bounded-read-3case-v4', case_id: 'pending',
    capsule_sha256: 'a'.repeat(40), parent_sha256: 'b'.repeat(40), child_sha256: 'a'.repeat(40),
    slot: 'small_single', spec_prompt_sha256: '7'.repeat(64), dsh_task_prompt_sha256: '0'.repeat(64),
    spec_sha256: sha(SPEC), source_diff_sha256: '3'.repeat(64), context_sha256: '2'.repeat(64),
    provenance_sha256: '5'.repeat(64), freeze_sha256: '4'.repeat(64), contract_sha256: '0'.repeat(64),
    controller_sha256: '8'.repeat(64), profile_sha256: '9'.repeat(64),
  }
  const contract = {
    schema_version: 3, identity,
    subject: { text: 'Distant source changes', sha256: sha('Distant source changes'), provenance: { source: 'capsule_metadata', capsule_sha256: identity.capsule_sha256, field: 'subject' } },
    accepted_spec: { text: SPEC, sha256: sha(SPEC), provenance: { handoff_id: 'fresh-v4', handoff_path: 'miner/spec-handoffs/fresh-v4.json', handoff_sha256: handoff.raw_attempt_sha256, provider: 'qwen', task6_importable: false } },
    v4_spec_context: { handoff, context_version: handoff.context_version, context_sha256: handoff.context_sha256, spec_prompt_sha256: handoff.spec_prompt_sha256, dsh_task_prompt_sha256: handoff.dsh_task_prompt_sha256, provenance_sha256: handoff.provenance_sha256, source_diff_sha256: handoff.source_diff_sha256, freeze_sha256: handoff.freeze_sha256, source_paths: handoff.source_paths, parent_file_sha256: handoff.parent_file_sha256, child_file_sha256: handoff.child_file_sha256, lint_version: handoff.leak_lint_version, lint_sha256: handoff.leak_lint_sha256 },
    source_paths: ['pkg/target.py'], target_paths: ['pkg/target.py'], target_line_counts: { 'pkg/target.py': 1 }, source_file_sha256: { 'pkg/target.py': sha('value = 1\n') }, changed_region_coordinates: [{ path: 'pkg/target.py', start_line: 1, end_line: 1 }],
  }
  identity.contract_sha256 = boundedReadContractSha256(contract)
  return contract
}

test('active v4 contract separates direct-spec and DSH task prompt identities', () => {
  const contract = v4Contract()
  assert.doesNotThrow(() => validateBoundedReadContract(contract))
  assert.notEqual(contract.identity.spec_prompt_sha256, contract.identity.dsh_task_prompt_sha256)
  assert.throws(() => validateBoundedReadContract({ ...contract, schema_version: 2 }), /schema|v4/i)
  assert.throws(() => validateBoundedReadContract({ ...contract, v4_spec_context: { ...contract.v4_spec_context, spec_prompt_sha256: 'f'.repeat(64) } }), /identity|prompt|context/i)
})

test('active v4 cross-binding rejects independent hash tampering', () => {
  for (const field of ['spec_prompt_sha256', 'dsh_task_prompt_sha256', 'context_sha256', 'source_diff_sha256', 'freeze_sha256', 'provenance_sha256', 'child_sha256']) {
    const contract = v4Contract()
    contract.identity[field] = field === 'child_sha256' ? 'c'.repeat(40) : 'f'.repeat(64)
    assert.throws(() => validateBoundedReadContract(contract), /identity|hash|context|v4/i, field)
  }
})

test('active v4 cross-binding rejects handoff source identity and lint tampering', () => {
  for (const field of ['capsule_sha256', 'parent_sha256', 'child_sha256']) {
    const contract = v4Contract()
    contract.v4_spec_context.handoff[field] = field === 'parent_sha256' ? 'c'.repeat(40) : 'd'.repeat(40)
    contract.identity.contract_sha256 = boundedReadContractSha256(contract)
    assert.throws(() => validateBoundedReadContract(contract), /identity|hash|context|v4/i, field)
  }
  const lint = v4Contract()
  lint.v4_spec_context.lint_sha256 = 'f'.repeat(64)
  lint.identity.contract_sha256 = boundedReadContractSha256(lint)
  assert.throws(() => validateBoundedReadContract(lint), /lint|identity|hash/i)
})
