import { createHash } from 'node:crypto'
import { chmod, lstat, mkdtemp, readFile, realpath, rename, rm, unlink, writeFile } from 'node:fs/promises'
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path'

export const BOUNDED_READ_LIMITS = Object.freeze({
  maxSearchMatches: 40,
  maxSearchMatchesPerSession: 40,
  maxViewLines: 200,
  maxReturnedLines: 800,
  maxReturnedChars: 40000,
})

const CONTRACT_KEYS = ['accepted_spec', 'changed_region_coordinates', 'identity', 'schema_version', 'source_file_sha256', 'source_paths', 'subject', 'target_line_counts', 'target_paths']
const IDENTITY_KEYS = ['case_id', 'capsule_sha256', 'contract_sha256', 'controller_sha256', 'experiment_id', 'parent_sha256', 'profile_sha256', 'prompt_sha256', 'slot', 'spec_sha256']
const V4_CONTRACT_KEYS = [...CONTRACT_KEYS, 'v4_spec_context']
const V4_IDENTITY_KEYS = IDENTITY_KEYS.filter((key) => key !== 'prompt_sha256').concat(['child_sha256', 'context_sha256', 'freeze_sha256', 'provenance_sha256', 'source_diff_sha256', 'spec_prompt_sha256', 'dsh_task_prompt_sha256'])
const PATH_FORBIDDEN_EXACT = new Set(['.env', '.git', '.hg', '.svn', '__pycache__', 'credential', 'credentials', 'key', 'keys', 'oracle', 'secret', 'secrets', 'test', 'tests'])
const ALTERNATE_EXPERIMENT_IDS = new Set([
  'qwen38-task5-alternate-bounded-read-3case-v1',
  'qwen38-task5-alternate-bounded-read-3case-v3',
  'qwen38-task5-alternate-bounded-read-3case-v5',
  'qwen38-task5-alternate-bounded-read-3case-v6',
])
const SPEC_EXPERIMENT_IDS = new Set([
  'qwen38-task5-alternate-bounded-read-spec-input-v1',
  'qwen38-task5-alternate-bounded-read-spec-input-v3',
  'qwen38-task5-alternate-bounded-read-spec-input-v5',
  'qwen38-task5-alternate-bounded-read-spec-input-v6',
])

function assertRecord(value, label) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) throw new TypeError(`${label} must be an object`)
  return value
}

function exactKeys(value, expected, label) {
  assertRecord(value, label)
  if (Object.keys(value).sort().join(',') !== expected.slice().sort().join(',')) throw new TypeError(`${label} schema mismatch`)
}

function hex(value, length, label) {
  if (typeof value !== 'string' || !new RegExp(`^[0-9a-f]{${length}}$`).test(value)) throw new TypeError(`${label} must be lowercase hexadecimal`)
  return value
}

export function validateBoundedReadPath(value, label = 'path') {
  if (typeof value !== 'string' || value.length === 0 || value.includes('\\') || isAbsolute(value) || /^[A-Za-z]:/.test(value)) throw new TypeError(`${label} must be a relative POSIX path`)
  if (value.split('/').some((part) => {
    const lower = part.toLowerCase()
    const base = lower.split('.')[0]
    return part.length === 0 || part === '.' || part === '..' || part.startsWith('.') || PATH_FORBIDDEN_EXACT.has(base) || /^test_/.test(base) || /_test$/.test(base) || ['reference', 'reference_diff', 'fix', 'fix_patch'].includes(base)
  })) throw new TypeError(`${label} contains a forbidden path component`)
  return value
}

function positive(value, label) {
  if (!Number.isInteger(value) || value < 1) throw new TypeError(`${label} must be a positive integer`)
  return value
}

function canonicalize(value) {
  if (Array.isArray(value)) return value.map(canonicalize)
  if (value !== null && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map((key) => [key, canonicalize(value[key])]))
  return value
}

export function canonicalBoundedReadJson(value) { return JSON.stringify(canonicalize(value)) }
function sha256(value) { return createHash('sha256').update(value, 'utf8').digest('hex') }

export function boundedReadContractSha256(contract) {
  const copy = JSON.parse(JSON.stringify(contract))
  if (copy.identity) {
    delete copy.identity.case_id
    delete copy.identity.contract_sha256
  }
  return sha256(canonicalBoundedReadJson(copy))
}

export function boundedReadSnapshotSha256(snapshot) {
  const copy = JSON.parse(JSON.stringify(snapshot))
  delete copy.snapshot_sha256
  return sha256(canonicalBoundedReadJson(copy))
}

export function boundedReadCaseId(identity) {
  return [identity.experiment_id, identity.slot, identity.capsule_sha256, identity.parent_sha256, identity.prompt_sha256, identity.spec_sha256, identity.contract_sha256, identity.controller_sha256, identity.profile_sha256].join(':')
}

export function boundedReadV4CaseId(identity) {
  return [identity.experiment_id, identity.slot, identity.capsule_sha256, identity.parent_sha256, identity.child_sha256, identity.spec_prompt_sha256, identity.dsh_task_prompt_sha256, identity.spec_sha256, identity.contract_sha256, identity.controller_sha256, identity.profile_sha256].join(':')
}

function validateSubject(value, identity) {
  exactKeys(value, ['provenance', 'sha256', 'text'], 'subject')
  if (typeof value.text !== 'string' || !value.text.trim()) throw new TypeError('subject.text must be nonempty')
  hex(value.sha256, 64, 'subject.sha256')
  if (sha256(value.text) !== value.sha256) throw new TypeError('subject hash mismatch')
  exactKeys(value.provenance, ['capsule_sha256', 'field', 'source'], 'subject.provenance')
  if (value.provenance.source !== 'capsule_metadata' || value.provenance.field !== 'subject' || value.provenance.capsule_sha256 !== identity.capsule_sha256) throw new TypeError('subject provenance mismatch')
}

function validateSpec(value, identity) {
  exactKeys(value, ['provenance', 'sha256', 'text'], 'accepted_spec')
  if (typeof value.text !== 'string' || !value.text.trim()) throw new TypeError('accepted_spec.text must be nonempty')
  hex(value.sha256, 64, 'accepted_spec.sha256')
  if (sha256(value.text) !== value.sha256 || value.sha256 !== identity.spec_sha256) throw new TypeError('accepted specification hash mismatch')
  exactKeys(value.provenance, ['handoff_id', 'handoff_path', 'handoff_sha256', 'provider', 'task6_importable'], 'accepted_spec.provenance')
  validateBoundedReadPath(value.provenance.handoff_path, 'accepted_spec.provenance.handoff_path')
  hex(value.provenance.handoff_sha256, 64, 'accepted_spec.provenance.handoff_sha256')
  if (value.provenance.provider !== 'qwen' || value.provenance.task6_importable !== false || typeof value.provenance.handoff_id !== 'string' || !value.provenance.handoff_id) throw new TypeError('accepted specification provenance is not fresh Qwen handoff')
}

function validateV4Handoff(value, identity) {
  assertRecord(value, 'v4_spec_context.handoff')
  for (const key of ['provider', 'spec', 'leak_lint_version', 'context_version', 'context_sha256', 'spec_prompt_sha256', 'dsh_task_prompt_sha256', 'spec_sha256', 'source_diff_sha256', 'freeze_sha256', 'provenance_sha256', 'capsule_sha256', 'parent_sha256', 'child_sha256', 'raw_attempt_sha256', 'source_paths', 'parent_file_sha256', 'child_file_sha256']) {
    if (!(key in value)) throw new TypeError(`v4 handoff missing ${key}`)
  }
  if (value.provider !== 'qwen' || value.task6_importable !== false || value.unclear !== false || value.leaked !== false || value.terminal !== true || value.attempt_count !== 1 || value.retry_count !== 0) throw new TypeError('v4 handoff is not a durable clean Qwen handoff')
  if (typeof value.spec !== 'string' || !value.spec.trim() || value.leak_lint_version !== 'spec-leak-lint-v2' || value.context_version !== 'bounded-spec-context-v4') throw new TypeError('v4 handoff lint/context mismatch')
  if (value.leak_lint_sha256 !== '876358ae3b51cf75c06b283c8e86bbdc5de2c1e8f8aa713064c40321d40a7a3a') throw new TypeError('v4 handoff lint-v2 hash is not active')
  for (const key of ['leak_lint_sha256', 'context_sha256', 'spec_prompt_sha256', 'dsh_task_prompt_sha256', 'spec_sha256', 'source_diff_sha256', 'freeze_sha256', 'provenance_sha256', 'raw_attempt_sha256']) hex(value[key], 64, `v4 handoff ${key}`)
  for (const key of ['capsule_sha256', 'parent_sha256', 'child_sha256']) hex(value[key], 40, `v4 handoff ${key}`)
  if (value.capsule_sha256 !== identity.capsule_sha256 || value.parent_sha256 !== identity.parent_sha256 || value.child_sha256 !== identity.child_sha256 || sha256(value.spec) !== value.spec_sha256 || value.context_sha256 !== identity.context_sha256 || value.spec_prompt_sha256 !== identity.spec_prompt_sha256 || value.dsh_task_prompt_sha256 !== identity.dsh_task_prompt_sha256 || value.source_diff_sha256 !== identity.source_diff_sha256 || value.freeze_sha256 !== identity.freeze_sha256 || value.provenance_sha256 !== identity.provenance_sha256) throw new TypeError('v4 handoff identity mismatch')
  if (!Array.isArray(value.source_paths) || value.source_paths.length === 0 || new Set(value.source_paths).size !== value.source_paths.length) throw new TypeError('v4 handoff source paths are invalid')
  for (const path of value.source_paths) validateBoundedReadPath(path, 'v4 handoff source_paths[]')
  for (const field of ['parent_file_sha256', 'child_file_sha256']) {
    exactKeys(value[field], value.source_paths, `v4 handoff ${field}`)
    for (const path of value.source_paths) hex(value[field][path], 64, `v4 handoff ${field}[${path}]`)
  }
}

export function validateBoundedReadContract(value, options = {}) {
  const isV4 = value?.schema_version === 3
  exactKeys(value, isV4 ? V4_CONTRACT_KEYS : CONTRACT_KEYS, 'bounded-read contract')
  if (value.schema_version !== 2 && value.schema_version !== 3) throw new TypeError('bounded-read contract schema_version must be 2 or 3')
  exactKeys(value.identity, isV4 ? V4_IDENTITY_KEYS : IDENTITY_KEYS, 'identity')
  const identity = value.identity
  if (identity.experiment_id.endsWith('-v4') && !isV4) throw new TypeError('active v4 identity requires schema 3 and a durable v4 handoff')
  if (!ALTERNATE_EXPERIMENT_IDS.has(identity.experiment_id) && !SPEC_EXPERIMENT_IDS.has(identity.experiment_id)) throw new TypeError('identity experiment ID is not preregistered')
  hex(identity.capsule_sha256, 40, 'identity.capsule_sha256')
  hex(identity.parent_sha256, 40, 'identity.parent_sha256')
  if (isV4) {
    hex(identity.child_sha256, 40, 'identity.child_sha256')
    if (identity.child_sha256 !== identity.capsule_sha256) throw new TypeError('v4 child/capsule identity mismatch')
    for (const key of ['context_sha256', 'freeze_sha256', 'provenance_sha256', 'source_diff_sha256']) hex(identity[key], 64, `identity.${key}`)
    if (!identity.experiment_id.endsWith('-v5') && !identity.experiment_id.endsWith('-v6')) throw new TypeError('v4 schema requires an exact preregistered v5/v6 experiment')
  }
  if (isV4) {
    hex(identity.spec_prompt_sha256, 64, 'identity.spec_prompt_sha256')
    hex(identity.dsh_task_prompt_sha256, 64, 'identity.dsh_task_prompt_sha256')
  } else {
    hex(identity.prompt_sha256, 64, 'identity.prompt_sha256')
  }
  hex(identity.spec_sha256, 64, 'identity.spec_sha256')
  hex(identity.contract_sha256, 64, 'identity.contract_sha256')
  hex(identity.controller_sha256, 64, 'identity.controller_sha256')
  hex(identity.profile_sha256, 64, 'identity.profile_sha256')
  if (typeof identity.slot !== 'string' || !identity.slot || typeof identity.case_id !== 'string' || !identity.case_id) throw new TypeError('identity slot/case_id must be nonempty')
  validateSubject(value.subject, identity)
  validateSpec(value.accepted_spec, identity)
  if (isV4) {
    exactKeys(value.v4_spec_context, ['child_file_sha256', 'context_sha256', 'context_version', 'dsh_task_prompt_sha256', 'freeze_sha256', 'handoff', 'lint_sha256', 'lint_version', 'parent_file_sha256', 'provenance_sha256', 'source_diff_sha256', 'source_paths', 'spec_prompt_sha256'], 'v4_spec_context')
    if (value.v4_spec_context.context_version !== 'bounded-spec-context-v4' || value.v4_spec_context.lint_version !== 'spec-leak-lint-v2' || value.v4_spec_context.context_sha256 !== identity.context_sha256 || value.v4_spec_context.spec_prompt_sha256 !== identity.spec_prompt_sha256 || value.v4_spec_context.dsh_task_prompt_sha256 !== identity.dsh_task_prompt_sha256 || value.v4_spec_context.source_diff_sha256 !== identity.source_diff_sha256 || value.v4_spec_context.freeze_sha256 !== identity.freeze_sha256 || value.v4_spec_context.provenance_sha256 !== identity.provenance_sha256) throw new TypeError('v4 spec context identity mismatch')
    if (value.v4_spec_context.lint_sha256 !== '876358ae3b51cf75c06b283c8e86bbdc5de2c1e8f8aa713064c40321d40a7a3a' || value.v4_spec_context.lint_sha256 !== value.v4_spec_context.handoff.leak_lint_sha256) throw new TypeError('v4 spec context lint identity mismatch')
    hex(value.v4_spec_context.lint_sha256, 64, 'v4_spec_context.lint_sha256')
    validateV4Handoff(value.v4_spec_context.handoff, identity)
    if (value.accepted_spec.provenance.handoff_sha256 !== value.v4_spec_context.handoff.raw_attempt_sha256) throw new TypeError('v4 handoff raw/provenance hash mismatch')
    if (value.v4_spec_context.source_paths.join('\u0000') !== value.v4_spec_context.handoff.source_paths.join('\u0000') || canonicalBoundedReadJson(value.v4_spec_context.parent_file_sha256) !== canonicalBoundedReadJson(value.v4_spec_context.handoff.parent_file_sha256) || canonicalBoundedReadJson(value.v4_spec_context.child_file_sha256) !== canonicalBoundedReadJson(value.v4_spec_context.handoff.child_file_sha256)) throw new TypeError('v4 handoff/source hash binding mismatch')
  }
  if (!Array.isArray(value.source_paths) || value.source_paths.length === 0) throw new TypeError('source_paths must be nonempty')
  const sourcePaths = value.source_paths.map((path) => validateBoundedReadPath(path, 'source_paths[]'))
  if (new Set(sourcePaths).size !== sourcePaths.length) throw new TypeError('source_paths must be unique')
  if (!Array.isArray(value.target_paths) || value.target_paths.length === 0) throw new TypeError('target_paths must be nonempty')
  const targetPaths = value.target_paths.map((path) => validateBoundedReadPath(path, 'target_paths[]'))
  if (new Set(targetPaths).size !== targetPaths.length || targetPaths.some((path) => !sourcePaths.includes(path))) throw new TypeError('target_paths must be unique source paths')
  if (isV4 && (value.v4_spec_context.source_paths.join('\u0000') !== sourcePaths.join('\u0000') || canonicalBoundedReadJson(value.v4_spec_context.parent_file_sha256) !== canonicalBoundedReadJson(value.source_file_sha256))) throw new TypeError('v4 contract/source path hash binding mismatch')
  exactKeys(value.target_line_counts, sourcePaths, 'target_line_counts')
  exactKeys(value.source_file_sha256, sourcePaths, 'source_file_sha256')
  for (const path of sourcePaths) {
    positive(value.target_line_counts[path], `target_line_counts[${path}]`)
    hex(value.source_file_sha256[path], 64, `source_file_sha256[${path}]`)
  }
  if (!Array.isArray(value.changed_region_coordinates)) throw new TypeError('changed_region_coordinates must be an array')
  const coordinates = value.changed_region_coordinates.map((coordinate, index) => {
    exactKeys(coordinate, ['end_line', 'path', 'start_line'], `changed_region_coordinates[${index}]`)
    validateBoundedReadPath(coordinate.path, `changed_region_coordinates[${index}].path`)
    if (!sourcePaths.includes(coordinate.path)) throw new TypeError('changed region is not source-only')
    positive(coordinate.start_line, 'changed region start_line')
    positive(coordinate.end_line, 'changed region end_line')
    if (coordinate.end_line < coordinate.start_line || coordinate.end_line - coordinate.start_line + 1 > BOUNDED_READ_LIMITS.maxViewLines) throw new TypeError('changed region range is invalid')
    return { path: coordinate.path, start_line: coordinate.start_line, end_line: coordinate.end_line }
  })
  if (identity.contract_sha256 !== '0'.repeat(64) && boundedReadContractSha256(value) !== identity.contract_sha256) throw new TypeError('contract hash mismatch')
  if (options.requireFinalIdentity && (!ALTERNATE_EXPERIMENT_IDS.has(identity.experiment_id) || identity.contract_sha256 === '0'.repeat(64) || identity.case_id === 'pending' || (isV4 ? boundedReadV4CaseId(identity) : boundedReadCaseId(identity)) !== identity.case_id)) throw new TypeError('final alternate case identity mismatch')
  return { schema_version: value.schema_version, identity: { ...identity }, subject: { ...value.subject, provenance: { ...value.subject.provenance } }, accepted_spec: { ...value.accepted_spec, provenance: { ...value.accepted_spec.provenance } }, ...(isV4 ? { v4_spec_context: JSON.parse(JSON.stringify(value.v4_spec_context)) } : {}), source_paths: sourcePaths, target_paths: targetPaths, target_line_counts: Object.fromEntries(sourcePaths.map((path) => [path, value.target_line_counts[path]])), source_file_sha256: Object.fromEntries(sourcePaths.map((path) => [path, value.source_file_sha256[path]])), changed_region_coordinates: coordinates }
}

function splitLines(text) {
  const lines = text.split(/\r?\n/)
  if (lines.at(-1) === '') lines.pop()
  return lines
}

function countOverlapping(text, needle) {
  let count = 0
  let offset = 0
  while (true) {
    const index = text.indexOf(needle, offset)
    if (index < 0) return count
    count += 1
    offset = index + 1
  }
}

function stateIdentity(stats, real) { return { realpath: real, dev: String(stats.dev), ino: String(stats.ino), mode: stats.mode & 0o777 } }
function sameState(left, right) { return left.sha256 === right.sha256 && JSON.stringify(left.identity) === JSON.stringify(right.identity) }

export class BoundedReadController {
  static async open(workspaceRoot, contract) {
    const normalized = validateBoundedReadContract(contract, { requireFinalIdentity: true })
    const root = resolve(workspaceRoot)
    const rootInfo = await lstat(root)
    if (!rootInfo.isDirectory() || rootInfo.isSymbolicLink()) throw new TypeError('workspace root must be a regular directory')
    const controller = new BoundedReadController(root, await realpath(root), normalized)
    for (const path of normalized.source_paths) {
      const state = await controller.#readState(path)
      if (state.sha256 !== normalized.source_file_sha256[path]) throw new TypeError(`source hash mismatch for ${path}`)
      if (splitLines(state.text).length !== normalized.target_line_counts[path]) throw new TypeError(`line count mismatch for ${path}`)
      controller.#states.set(path, state)
    }
    for (const coordinate of normalized.changed_region_coordinates) {
      const lines = splitLines(controller.#states.get(coordinate.path).text)
      if (coordinate.end_line > lines.length) throw new TypeError(`changed region is not enclosing source for ${coordinate.path}`)
      controller.#excerpts.push({ path: coordinate.path, start_line: coordinate.start_line, end_line: coordinate.end_line, text: lines.slice(coordinate.start_line - 1, coordinate.end_line).join('\n') })
    }
    return controller
  }

  #root
  #realRoot
  #contract
  #states = new Map()
  #excerpts = []
  #tail = Promise.resolve()
  #finished = false
  #metrics = { assistant_chunks: null, edit_count: 0, finish_count: 0, read_calls: 0, read_chars: 0, read_lines: 0, search_matches: 0, tool_result_bytes: 0, truncated_results: 0 }

  constructor(root, realRoot, contract) { this.#root = root; this.#realRoot = realRoot; this.#contract = contract }
  #enqueue(operation) {
    const task = this.#tail.then(async () => { if (this.#finished) throw new Error('bounded-read session is terminal'); return operation() })
    this.#tail = task.catch(() => {})
    return task
  }
  #record(value) { this.#metrics.tool_result_bytes += Buffer.byteLength(JSON.stringify(value), 'utf8'); return value }
  #truncated(value, reason) { this.#metrics.truncated_results += 1; return { ...value, truncated: true, truncation_reason: reason } }

  async #assertNoSymlinkComponents(full, path) {
    let current = this.#root
    for (const component of path.split('/')) {
      current = join(current, component)
      const info = await lstat(current)
      if (info.isSymbolicLink()) throw new TypeError(`symlink path rejected: ${path}`)
    }
  }
  async #resolveFile(path) {
    validateBoundedReadPath(path)
    if (!this.#contract.source_paths.includes(path)) throw new TypeError('path is not in the source allowlist')
    const full = resolve(this.#root, ...path.split('/'))
    const relativePath = relative(this.#realRoot, full)
    if (relativePath === '..' || relativePath.startsWith(`..${sep}`) || isAbsolute(relativePath)) throw new TypeError('path escaped workspace')
    await this.#assertNoSymlinkComponents(full, path)
    const info = await lstat(full)
    if (!info.isFile()) throw new TypeError('source path must be a regular file')
    const fileRelative = relative(this.#realRoot, await realpath(full))
    if (fileRelative === '..' || fileRelative.startsWith(`..${sep}`) || isAbsolute(fileRelative)) throw new TypeError('source file escaped workspace')
    return full
  }
  async #readState(path) { const file = await this.#resolveFile(path); const info = await lstat(file); const real = await realpath(file); const text = await readFile(file, 'utf8'); return { file, text, sha256: sha256(text), identity: stateIdentity(info, real) } }
  async #readStableState(path) { const state = await this.#readState(path); const expected = this.#states.get(path); if (expected && !sameState(expected, state)) throw new Error(`source identity or hash changed: ${path}`); return state }

  async sourceView(args) {
    return this.#enqueue(async () => {
      exactKeys(args, ['end_line', 'path', 'start_line'], 'source_view')
      positive(args.start_line, 'start_line'); positive(args.end_line, 'end_line')
      if (args.end_line < args.start_line) throw new TypeError('end_line must not precede start_line')
      this.#metrics.read_calls += 1
      const state = await this.#readStableState(args.path)
      const lines = splitLines(state.text); const requestedEnd = Math.min(args.end_line, lines.length); const perCallEnd = Math.min(requestedEnd, args.start_line + BOUNDED_READ_LIMITS.maxViewLines - 1)
      let reason = args.end_line > perCallEnd ? 'per_call_line_cap' : null; const output = []
      for (let lineNumber = args.start_line; lineNumber <= perCallEnd; lineNumber += 1) {
        if (this.#metrics.read_lines >= BOUNDED_READ_LIMITS.maxReturnedLines) { reason = 'session_line_cap'; break }
        const text = lines[lineNumber - 1]
        if (this.#metrics.read_chars + text.length > BOUNDED_READ_LIMITS.maxReturnedChars) { reason = 'session_char_cap'; break }
        output.push({ line: lineNumber, text }); this.#metrics.read_lines += 1; this.#metrics.read_chars += text.length
      }
      if (args.end_line > lines.length && !reason) reason = 'end_of_file'
      const result = { path: args.path, start_line: args.start_line, end_line: args.end_line, lines: output, truncated: Boolean(reason) }
      return this.#record(reason ? this.#truncated(result, reason) : result)
    })
  }

  async sourceSearch(args) {
    return this.#enqueue(async () => {
      assertRecord(args, 'source_search'); if (Object.keys(args).some((key) => !['path', 'query'].includes(key))) throw new TypeError('source_search schema mismatch')
      if (typeof args.query !== 'string' || args.query.trim().length === 0 || args.query.length > 256) throw new TypeError('query must be 1..256 characters')
      const path = args.path ?? null; if (path !== null) validateBoundedReadPath(path, 'path'); if (path !== null && !this.#contract.source_paths.includes(path)) throw new TypeError('path is not in the source allowlist')
      this.#metrics.read_calls += 1; const matches = []; let reason = null
      for (const candidate of path === null ? this.#contract.source_paths : [path]) {
        const lines = splitLines((await this.#readStableState(candidate)).text)
        for (let index = 0; index < lines.length; index += 1) {
          if (!lines[index].includes(args.query)) continue
          if (matches.length >= BOUNDED_READ_LIMITS.maxSearchMatches) { reason = 'search_match_cap'; break }
          if (this.#metrics.search_matches >= BOUNDED_READ_LIMITS.maxSearchMatchesPerSession) { reason = 'session_search_match_cap'; break }
          if (this.#metrics.read_lines >= BOUNDED_READ_LIMITS.maxReturnedLines) { reason = 'session_line_cap'; break }
          if (this.#metrics.read_chars + lines[index].length > BOUNDED_READ_LIMITS.maxReturnedChars) { reason = 'session_char_cap'; break }
          matches.push({ path: candidate, line: index + 1, text: lines[index] }); this.#metrics.search_matches += 1; this.#metrics.read_lines += 1; this.#metrics.read_chars += lines[index].length
        }
        if (reason) break
      }
      const result = { query: args.query, path, matches, truncated: Boolean(reason) }
      return this.#record(reason ? this.#truncated(result, reason) : result)
    })
  }

  async #lock(path) {
    const lockPath = join(dirname(path), `.benchme-bounded-edit-${sha256(path).slice(0, 16)}.lock`)
    try { await writeFile(lockPath, `${process.pid}\n`, { flag: 'wx' }) } catch (error) { throw new Error(`source edit lock unavailable: ${error?.code ?? error}`) }
    return lockPath
  }

  async sourceEdit(args) {
    return this.#enqueue(async () => {
      exactKeys(args, ['new_text', 'old_text', 'path'], 'source_edit'); validateBoundedReadPath(args.path)
      if (!this.#contract.target_paths.includes(args.path)) throw new TypeError('path is not in the edit allowlist')
      if (typeof args.old_text !== 'string' || args.old_text.length === 0) throw new TypeError('old_text must be nonempty')
      if (typeof args.new_text !== 'string') throw new TypeError('new_text must be a string')
      if (args.old_text === args.new_text) throw new TypeError('source_edit no-op is rejected')
      const initial = await this.#readStableState(args.path); const lockPath = await this.#lock(initial.file); let temporaryDirectory = null
      try {
        const before = await this.#readStableState(args.path); if (!sameState(initial, before)) throw new Error('source changed before edit')
        const occurrences = countOverlapping(before.text, args.old_text); if (occurrences !== 1) throw new TypeError(`edit anchor must occur exactly once, got ${occurrences}`)
        const offset = before.text.indexOf(args.old_text); const after = before.text.slice(0, offset) + args.new_text + before.text.slice(offset + args.old_text.length)
        temporaryDirectory = await mkdtemp(join(dirname(initial.file), '.benchme-bounded-edit-')); const temporaryFile = join(temporaryDirectory, 'replacement')
        await writeFile(temporaryFile, after, 'utf8'); await chmod(temporaryFile, before.identity.mode)
        const beforeRename = await this.#readStableState(args.path)
        if (!sameState(before, beforeRename) || countOverlapping(beforeRename.text, args.old_text) !== 1) throw new Error('source changed before atomic rename')
        await rename(temporaryFile, initial.file)
        const afterState = await this.#readState(args.path); if (afterState.text !== after || afterState.sha256 !== sha256(after)) throw new Error('atomic edit verification failed')
        this.#states.set(args.path, afterState); this.#metrics.edit_count += 1
        return this.#record({ status: 'applied', path: args.path, occurrences, bytes_written: Buffer.byteLength(after, 'utf8'), new_sha256: sha256(after), edit_count: this.#metrics.edit_count })
      } finally { if (temporaryDirectory) await rm(temporaryDirectory, { recursive: true, force: true }); await unlink(lockPath).catch(() => {}) }
    })
  }

  telemetry() { return { ...this.#metrics } }

  #finishPayload() {
    const priorBytes = this.#metrics.tool_result_bytes
    let resultBytes = 0
    for (let attempt = 0; attempt < 20; attempt += 1) {
      const counters = { ...this.#metrics, tool_result_bytes: priorBytes + resultBytes, finish_count: 1 }
      const snapshot = { schema_version: 1, session_id: this.#contract.identity.case_id, contract_sha256: this.#contract.identity.contract_sha256, ...(this.#contract.schema_version === 3 ? { spec_prompt_sha256: this.#contract.identity.spec_prompt_sha256, dsh_task_prompt_sha256: this.#contract.identity.dsh_task_prompt_sha256 } : {}), counters: { ...counters }, snapshot_sha256: '' }
      snapshot.snapshot_sha256 = boundedReadSnapshotSha256(snapshot)
      const payload = { status: 'finished', receipt: 'compact', telemetry: { ...counters }, bounded_read_snapshot: snapshot }
      const next = Buffer.byteLength(JSON.stringify(payload), 'utf8')
      if (next === resultBytes) {
        this.#metrics.tool_result_bytes = priorBytes + resultBytes
        return payload
      }
      resultBytes = next
    }
    throw new Error('bounded-read terminal telemetry byte count did not converge')
  }

  async finishEdit(exec) {
    return this.#enqueue(async () => {
      if (this.#metrics.edit_count === 0) throw new Error('finish_edit requires a nonempty edit')
      this.#finished = true; this.#metrics.finish_count += 1; const payload = this.#finishPayload(); exec.concludeTurn(); return payload
    })
  }
}
