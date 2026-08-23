import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createPreStepLimiter, finishEdit, finishSemanticEdit, validateSemanticClaim } from '../benchme-budget-core.mjs'

const PLUGIN = join(fileURLToPath(new URL('.', import.meta.url)), '..', 'benchme-budget-plugin.mjs')

test('step limiter admits sixteen model requests and rejects the seventeenth', async () => {
  const listener = createPreStepLimiter(16)
  const agent = {}
  let delegated = 0
  for (let request = 1; request <= 16; request += 1) {
    const result = await listener({ agent }, async () => {
      delegated += 1
      return { kind: 'enter', messages: [] }
    })
    assert.equal(result.kind, 'enter')
  }
  assert.deepEqual(await listener({ agent }, async () => {
    delegated += 1
    return { kind: 'enter', messages: [] }
  }), { kind: 'reject' })
  assert.equal(delegated, 16)
})

test('step limiter counts agents independently and does not count downstream rejection', async () => {
  const listener = createPreStepLimiter(1)
  const first = {}
  const second = {}
  assert.deepEqual(await listener({ agent: first }, async () => ({ kind: 'reject' })), { kind: 'reject' })
  assert.equal((await listener({ agent: first }, async () => ({ kind: 'enter', messages: [] }))).kind, 'enter')
  assert.equal((await listener({ agent: second }, async () => ({ kind: 'enter', messages: [] }))).kind, 'enter')
})

test('finishEdit marks the successful tool result terminal exactly once', () => {
  let conclusions = 0
  const value = finishEdit({ concludeTurn() { conclusions += 1 } })
  assert.equal(conclusions, 1)
  assert.equal(typeof value, 'string')
  assert.ok(value.length > 0)
})

test('finishSemanticEdit requires the exact nonempty claim and frozen confidence enum', () => {
  let conclusions = 0
  const claim = finishSemanticEdit({ concludeTurn() { conclusions += 1 } }, {
    why_wrong: 'reverses the boundary for empty input',
    distinguishing_input: 'value(0) returns 1 instead of 0',
    confidence: 'medium',
  })
  assert.deepEqual(claim, {
    why_wrong: 'reverses the boundary for empty input',
    distinguishing_input: 'value(0) returns 1 instead of 0',
    confidence: 'medium',
  })
  assert.equal(conclusions, 1)
  assert.throws(() => finishSemanticEdit({ concludeTurn() {} }, {
    why_wrong: '', distinguishing_input: 'x', confidence: 'medium',
  }), /why_wrong/)
  assert.throws(() => finishSemanticEdit({ concludeTurn() {} }, {
    why_wrong: 'wrong', distinguishing_input: 'x', confidence: 'certain',
  }), /confidence/)
  for (const placeholder of ['n/a', 'na', 'unknown', 'none', 'same']) {
    assert.throws(() => finishSemanticEdit({ concludeTurn() {} }, {
      why_wrong: placeholder, distinguishing_input: 'value(0)', confidence: 'medium',
    }), /concrete/)
    assert.throws(() => finishSemanticEdit({ concludeTurn() {} }, {
      why_wrong: 'wrong', distinguishing_input: placeholder, confidence: 'medium',
    }), /concrete/)
  }
  assert.deepEqual(validateSemanticClaim({
    why_wrong: ' wrong ', distinguishing_input: ' concrete input ', confidence: 'low',
  }), {
    why_wrong: 'wrong', distinguishing_input: 'concrete input', confidence: 'low',
  })
})

test('semantic plugin declares the DSH implicit parameter map rather than a raw JSON schema', () => {
  const source = readFileSync(PLUGIN, 'utf8')
  assert.equal(source.includes('parameters: {\n        why_wrong:'), true)
  assert.equal(source.includes('parameters: {\n        type:'), false)
  assert.equal(source.includes('        required: ['), false)
})
