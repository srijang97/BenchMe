import test from 'node:test'
import assert from 'node:assert/strict'
import { createPreStepLimiter, finishEdit } from '../benchme-budget-core.mjs'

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
