import test from 'node:test'
import assert from 'node:assert/strict'
import { link, mkdtemp, mkdir, readFile, stat, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import BenchmeGuard from '../benchme-guard.js'

async function fixture() {
  const root = await mkdtemp(join(tmpdir(), 'benchme-opencode-guard-'))
  const workspace = join(root, 'workspace')
  const evidence = join(root, 'evidence', 'guard-events.jsonl')
  await mkdir(join(workspace, 'src'), { recursive: true })
  await mkdir(join(workspace, 'docs'), { recursive: true })
  await writeFile(join(workspace, 'src', 'target.py'), 'value = 1\n')
  await writeFile(join(workspace, 'src', 'helper.py'), 'value = 2\n')
  return { root, workspace: resolve(workspace), evidence, target: join(workspace, 'src', 'target.py') }
}

const openHooks = []

async function call(hooks, tool, args, output = { args: { ...args } }) {
  await hooks['tool.execute.before']({ tool, sessionID: 'session-1', callID: `call-${tool}` }, output)
  return output
}

async function plugin(options, context = null) {
  const hooks = context === null ? await BenchmeGuard(options) : await BenchmeGuard(context, options)
  openHooks.push(hooks)
  return hooks
}

test.afterEach(async () => {
  const hooks = openHooks.splice(0)
  await Promise.all(hooks.map((item) => item['tool.execute.before'].close()))
})

test('allowed read and searches are canonicalized under the workspace', async () => {
  const { workspace, evidence } = await fixture()
  const hooks = await plugin({ workspace, evidencePath: evidence, writeAllowlist: ['src/target.py'] })

  const readOutput = await call(hooks, 'read', { filePath: 'src/target.py' })
  assert.equal(readOutput.args.filePath, join(workspace, 'src', 'target.py'))

  const editOutput = await call(hooks, 'edit', {
    filePath: join(workspace, 'src', 'target.py'),
    oldString: 'value = 1',
    newString: 'value = 3',
  })
  assert.equal(editOutput.args.filePath, join(workspace, 'src', 'target.py'))

  const globOutput = await call(hooks, 'glob', { pattern: '*.py' })
  assert.equal(globOutput.args.path, workspace)
  const grepOutput = await call(hooks, 'grep', { pattern: 'value' })
  assert.equal(grepOutput.args.path, workspace)
  const directoryOutput = await call(hooks, 'read', { filePath: 'docs' })
  assert.equal(directoryOutput.args.filePath, join(workspace, 'docs'))
})

test('missing optional search roots resolve to the canonical workspace', async () => {
  const { workspace, evidence } = await fixture()
  const hooks = await plugin({ workspace, evidencePath: evidence, writeAllowlist: [] })

  for (const [tool, args] of [['glob', { pattern: '**/*.py' }], ['grep', { pattern: 'value' }]]) {
    const output = await call(hooks, tool, args)
    assert.equal(output.args.path, workspace)
  }
})

test('the standard two-argument OpenCode factory uses load options over context values', async () => {
  const { root, workspace, evidence } = await fixture()
  const contextWorkspace = join(root, 'context-workspace')
  const contextEvidence = join(root, 'context-evidence.jsonl')
  await mkdir(join(contextWorkspace, 'src'), { recursive: true })
  await writeFile(join(contextWorkspace, 'src', 'wrong.py'), 'wrong = true\n')

  const hooks = await plugin(
    { workspace, evidence, writeAllowlist: ['src/target.py'] },
    { directory: contextWorkspace, workspace: contextWorkspace, evidencePath: contextEvidence, writeAllowlist: [] },
  )
  const output = await call(hooks, 'edit', {
    filePath: 'src/target.py',
    oldString: 'value = 1',
    newString: 'value = 4',
  })
  assert.equal(output.args.filePath, join(workspace, 'src', 'target.py'))
  assert.match(await readFile(evidence, 'utf8'), /"decision":"allow"/)
  await assert.rejects(readFile(contextEvidence, 'utf8'), /ENOENT/)
})

test('outside paths, symlink targets, new files, and non-allowlisted edits are denied before execution', async (t) => {
  const { root, workspace, evidence } = await fixture()
  const outside = join(root, 'outside.txt')
  await writeFile(outside, 'credential-value\n')
  try {
    await symlink(outside, join(workspace, 'src', 'link.txt'))
  } catch (error) {
    if (error?.code === 'EPERM' || error?.code === 'EACCES') {
      t.skip(`symlink test requires filesystem privilege: ${error.code}`)
      return
    }
    throw error
  }
  const hooks = await plugin({ workspace, evidencePath: evidence, writeAllowlist: ['src/target.py'] })

  await assert.rejects(call(hooks, 'read', { filePath: outside }), /denied|workspace|symlink/i)
  await assert.rejects(call(hooks, 'read', { filePath: 'src/link.txt' }), /denied|symlink|reparse/i)
  await assert.rejects(call(hooks, 'edit', { filePath: 'src/new.py', oldString: '', newString: 'x' }), /denied|existing/i)
  await assert.rejects(call(hooks, 'edit', { filePath: 'src/helper.py', oldString: 'value = 2', newString: 'x' }), /denied|allowlist/i)
})

test('unknown tools and malformed argument shapes fail closed', async () => {
  const { workspace, evidence } = await fixture()
  const hooks = await plugin({ workspace, evidencePath: evidence, writeAllowlist: ['src/target.py'] })

  await assert.rejects(call(hooks, 'bash', { command: 'type credentials.txt' }), /denied|unknown/i)
  await assert.rejects(call(hooks, 'list', {}), /denied|unknown/i)
  await assert.rejects(call(hooks, 'read', { filePath: 'src/target.py', unexpected: true }), /argument|shape|denied/i)
  await assert.rejects(call(hooks, 'edit', { filePath: 'src/target.py', oldString: 'x' }), /argument|shape|denied/i)
})

test('evidence is created fresh and an existing path is rejected before hook use', async () => {
  const { workspace, evidence } = await fixture()
  const hooks = await plugin({ workspace, evidencePath: evidence, writeAllowlist: [] })
  assert.equal((await stat(evidence)).isFile(), true)
  await assert.rejects(
    plugin({ workspace, evidencePath: evidence, writeAllowlist: [] }),
    /exist|evidence/i,
  )
  await hooks['tool.execute.before']({ tool: 'grep', sessionID: 's', callID: 'c' }, { args: { pattern: 'value' } })
})

test('direct hook exposes an idempotent evidence close for test and host lifecycle cleanup', async () => {
  const { workspace, evidence } = await fixture()
  const hooks = await plugin({ workspace, evidencePath: evidence, writeAllowlist: [] })
  assert.equal(typeof hooks['tool.execute.before'].close, 'function')
  await hooks['tool.execute.before'].close()
  await hooks['tool.execute.before'].close()
})

test('evidence refuses an existing hardlink without following it', async () => {
  const { root, workspace } = await fixture()
  const target = join(root, 'evidence-target.jsonl')
  const hardlink = join(root, 'hardlink-evidence.jsonl')
  await writeFile(target, 'existing\n')
  await link(target, hardlink)
  await assert.rejects(
    plugin({ workspace, evidencePath: hardlink, writeAllowlist: [] }),
    /exist|evidence/i,
  )
})

test('evidence refuses a symlinked path and a parent resolving inside the workspace', async (t) => {
  const { root, workspace } = await fixture()
  const outside = join(root, 'outside-evidence.jsonl')
  await writeFile(outside, 'existing\n')
  const evidenceLink = join(root, 'evidence-link.jsonl')
  const parentLink = join(root, 'evidence-parent-link')
  try {
    await symlink(outside, evidenceLink)
    await symlink(workspace, parentLink, 'dir')
  } catch (error) {
    if (error?.code === 'EPERM' || error?.code === 'EACCES') {
      t.skip(`symlink test requires filesystem privilege: ${error.code}`)
      return
    }
    throw error
  }
  await assert.rejects(
    plugin({ workspace, evidencePath: evidenceLink, writeAllowlist: [] }),
    /exist|evidence/i,
  )
  await assert.rejects(
    plugin({ workspace, evidencePath: join(parentLink, 'events.jsonl'), writeAllowlist: [] }),
    /outside|evidence/i,
  )
})

test('every decision appends a durable redacted event without source contents or credentials', async () => {
  const { workspace, evidence } = await fixture()
  const hooks = await plugin({ workspace, evidencePath: evidence, writeAllowlist: ['src/target.py'] })

  await call(hooks, 'read', { filePath: 'src/target.py' })
  await assert.rejects(call(hooks, 'read', { filePath: join(workspace, 'missing.txt'), token: 'credential-value' }))
  await assert.rejects(call(hooks, 'unknown', { password: 'credential-value' }))

  const lines = (await readFile(evidence, 'utf8')).trim().split('\n').map((line) => JSON.parse(line))
  assert.equal(lines.length, 3)
  assert.deepEqual(lines.map((line) => line.decision), ['allow', 'deny', 'deny'])
  assert.ok(lines.every((line) => line.event === 'guard_decision'))
  const raw = await readFile(evidence, 'utf8')
  assert.doesNotMatch(raw, /value = 1|credential-value|password/)
  assert.ok(lines.every((line) => !('args' in line)))
})
