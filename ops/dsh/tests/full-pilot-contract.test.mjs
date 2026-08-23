import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')

test('standard full-pilot profile has the named envelope and tool surface', async () => {
  const profile = await readFile(join(root, 'benchme.cordis.full-pilot.patch.yml'), 'utf8')
  assert.match(profile, /maxSteps: 32/)
  assert.match(profile, /maxTokens: 16384/)
  assert.match(profile, /timeoutSeconds: 1800/)
  assert.match(profile, /tool-bash\n\s+disabled: false/)
  assert.match(profile, /tool-str-replace-editor\n\s+disabled: false/)
  assert.match(profile, /retry[\s\S]*disabled: true/)
  assert.match(profile, /tool-jobs\n\s+disabled: true/)
})

test('standard launchers are separate and use jobs 1, 2, or 4', async () => {
  const caseScript = await readFile(join(root, 'run_case_standard.sh'), 'utf8')
  const batchScript = await readFile(join(root, 'run_batch_standard.sh'), 'utf8')
  assert.match(caseScript, /1800|timeout/)
  assert.match(caseScript, /benchme\.cordis\.full-pilot\.patch\.yml/)
  assert.match(batchScript, /jobs must be one of 1, 2, or 4/)
  assert.match(batchScript, /run_case_standard\.sh/)
  const plugin = await readFile(join(root, 'benchme-budget-plugin.mjs'), 'utf8')
  assert.match(plugin, /finish_semantic_edit/)
})
