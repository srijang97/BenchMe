import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')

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
  assert.match(caseScript, /EXPECTED_DSH_IMAGE_DIGEST/)
  assert.match(caseScript, /network inspect/)
  assert.match(caseScript, /vllm_networks/)
  assert.match(batchScript, /duplicate case_id/)
  assert.match(batchScript, /aggregate\.json/)
  const plugin = await readFile(join(root, 'benchme-budget-plugin.mjs'), 'utf8')
  assert.match(plugin, /finish_semantic_edit/)
})
