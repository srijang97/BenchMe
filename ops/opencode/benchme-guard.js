import { createHash } from 'node:crypto'
import { lstat, mkdir, open, realpath } from 'node:fs/promises'
import { basename, dirname, isAbsolute, join, relative, resolve } from 'node:path'

const ALLOWED_TOOLS = new Set(['read', 'glob', 'grep', 'edit'])
const WINDOWS_DRIVE = /^[A-Za-z]:/

class GuardDeniedError extends Error {
  constructor(reason) {
    super(`BenchMe guard denied tool execution: ${reason}`)
    this.name = 'GuardDeniedError'
    this.code = 'BENCHME_GUARD_DENIED'
  }
}

function text(value, label) {
  if (typeof value !== 'string' || value.length === 0 || value.includes('\0')) {
    throw new GuardDeniedError(`${label} must be a nonempty NUL-free string`)
  }
  return value
}

function plainObject(value) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return false
  const prototype = Object.getPrototypeOf(value)
  return prototype === Object.prototype || prototype === null
}

function portable(value) {
  return text(value, 'path').replaceAll('\\', '/')
}

function portableAbsolute(value) {
  const candidate = portable(value)
  if (WINDOWS_DRIVE.test(candidate) && !candidate.slice(2).startsWith('/')) {
    throw new GuardDeniedError('drive-relative path is not safe')
  }
  return candidate.startsWith('/') || WINDOWS_DRIVE.test(candidate)
}

function canonicalRelativePath(value) {
  const candidate = portable(value)
  if (portableAbsolute(candidate)) throw new GuardDeniedError('absolute path is not relative')
  const parts = []
  for (const part of candidate.split('/')) {
    if (part === '' || part === '.') continue
    if (part === '..') {
      if (parts.length === 0) throw new GuardDeniedError('path escapes workspace')
      parts.pop()
    } else {
      parts.push(part)
    }
  }
  if (parts.length === 0) throw new GuardDeniedError('path must name a relative entry')
  return parts.join('/')
}

function safePattern(value) {
  const candidate = portable(value)
  if (portableAbsolute(candidate)) throw new GuardDeniedError('glob pattern is absolute')
  const parts = []
  for (const part of candidate.split('/')) {
    if (part === '' || part === '.') continue
    if (part === '..') {
      if (parts.length === 0) throw new GuardDeniedError('glob pattern escapes workspace')
      parts.pop()
    } else {
      parts.push(part)
    }
  }
  if (parts.length === 0) throw new GuardDeniedError('glob pattern must be nonempty')
  return parts.join('/')
}

function pathHash(value) {
  return createHash('sha256').update(String(value), 'utf8').digest('hex')
}

function safeIdentifier(value) {
  if (typeof value !== 'string') return null
  if (/^[A-Za-z0-9._:-]{1,128}$/.test(value)) return value
  return pathHash(value)
}

function contained(root, candidate) {
  const remainder = relative(root, candidate)
  return remainder === '' || (!isAbsolute(remainder) && remainder !== '..' && !remainder.startsWith(`..${'/'}`) && !remainder.startsWith(`..${'\\'}`))
}

function samePath(left, right) {
  return process.platform === 'win32' ? left.toLowerCase() === right.toLowerCase() : left === right
}

async function rejectReparseComponents(root, lexical) {
  const remainder = relative(root, lexical)
  if (remainder === '' || isAbsolute(remainder)) return
  let current = root
  for (const component of remainder.split(/[\\/]/)) {
    current = join(current, component)
    const info = await lstat(current)
    if (info.isSymbolicLink()) throw new GuardDeniedError('symlink or reparse component')
    const resolved = await realpath(current)
    if (!samePath(resolve(current), resolved)) throw new GuardDeniedError('symlink or reparse component')
  }
}

async function resolveContainedPath(workspace, requested) {
  const rootLexical = resolve(workspace)
  const workspaceInfo = await lstat(rootLexical)
  if (workspaceInfo.isSymbolicLink()) throw new GuardDeniedError('workspace is a symlink or reparse point')
  const root = await realpath(rootLexical)
  if (!samePath(rootLexical, root)) throw new GuardDeniedError('workspace is a symlink or reparse point')
  const raw = text(requested, 'path')
  const lexical = portableAbsolute(raw)
    ? resolve(portable(raw))
    : resolve(rootLexical, portable(raw))
  const followed = await realpath(lexical)
  if (!contained(root, followed)) throw new GuardDeniedError('path is outside workspace')
  await rejectReparseComponents(root, lexical)
  if (!samePath(resolve(lexical), followed)) throw new GuardDeniedError('symlink or reparse target')
  return { root, lexical, followed }
}

async function resolveGuardPath(workspace, requested) {
  return (await resolveContainedPath(workspace, requested)).followed
}

async function existingReadTarget(workspace, requested) {
  const resolved = await resolveContainedPath(workspace, requested)
  const info = await lstat(resolved.followed)
  if ((!info.isFile() && !info.isDirectory()) || info.isSymbolicLink()) {
    throw new GuardDeniedError('target is not an existing regular file or directory')
  }
  return resolved
}

async function existingSearchRoot(workspace, requested) {
  const resolved = await resolveContainedPath(workspace, requested)
  const info = await lstat(resolved.followed)
  if (!info.isDirectory() && !info.isFile()) throw new GuardDeniedError('search root is not an existing entry')
  return resolved
}

function exactArguments(args, required, optional) {
  if (!plainObject(args)) throw new GuardDeniedError('arguments must be an object')
  const allowed = new Set([...required, ...optional])
  for (const key of Object.keys(args)) {
    if (!allowed.has(key)) throw new GuardDeniedError('unknown argument shape')
  }
  for (const key of required) {
    if (!(key in args)) throw new GuardDeniedError('missing required argument')
  }
}

function optionalNonnegativeInteger(args, key) {
  if (!(key in args)) return
  if (!Number.isInteger(args[key]) || args[key] < 0) throw new GuardDeniedError(`${key} must be a nonnegative integer`)
}

function optionalStringArray(args, key) {
  if (!(key in args)) return
  if (!Array.isArray(args[key]) || args[key].some((value) => typeof value !== 'string')) {
    throw new GuardDeniedError(`${key} must be a string array`)
  }
}

function validateToolArguments(tool, args) {
  if (tool === 'read') {
    exactArguments(args, ['filePath'], ['offset', 'limit'])
    text(args.filePath, 'filePath')
    optionalNonnegativeInteger(args, 'offset')
    optionalNonnegativeInteger(args, 'limit')
    return
  }
  if (tool === 'glob') {
    exactArguments(args, ['pattern'], ['path'])
    safePattern(text(args.pattern, 'pattern'))
    if ('path' in args) text(args.path, 'path')
    return
  }
  if (tool === 'grep') {
    exactArguments(args, ['pattern'], ['path', 'include'])
    text(args.pattern, 'pattern')
    if ('path' in args) text(args.path, 'path')
    if ('include' in args) text(args.include, 'include')
    return
  }
  if (tool === 'edit') {
    exactArguments(args, ['filePath', 'oldString', 'newString'], ['replaceAll'])
    text(args.filePath, 'filePath')
    if (typeof args.oldString !== 'string' || typeof args.newString !== 'string') {
      throw new GuardDeniedError('edit strings must be strings')
    }
    if ('replaceAll' in args && typeof args.replaceAll !== 'boolean') {
      throw new GuardDeniedError('replaceAll must be boolean')
    }
    return
  }
  throw new GuardDeniedError('unknown tool')
}

function allowlistSet(values) {
  if (!Array.isArray(values)) throw new TypeError('writeAllowlist must be an array')
  return new Set(values.map((value) => pathKey(canonicalRelativePath(value))))
}

function pathKey(value) {
  return process.platform === 'win32' ? value.toLowerCase() : value
}

function eventTool(inputTool) {
  return ALLOWED_TOOLS.has(inputTool) ? inputTool : '<unknown>'
}

function makeEvent(input, tool, decision, reason, relativePath = null) {
  const event = {
    schema_version: 1,
    event: 'guard_decision',
    decision,
    tool: eventTool(tool),
    session_id: safeIdentifier(input?.sessionID),
    call_id: safeIdentifier(input?.callID),
    reason,
  }
  if (relativePath !== null) event.path = relativePath
  else event.path_sha256 = null
  return `${JSON.stringify(event)}\n`
}

function createDurableAppender(handle) {
  let queue = Promise.resolve()
  let closePromise = null
  const write = async (line) => {
    await handle.write(line, undefined, 'utf8')
    await handle.sync()
  }
  const append = (line) => {
    const next = queue.then(() => write(line))
    queue = next.catch(() => {})
    return next
  }
  append.close = () => {
    closePromise ??= queue.then(() => handle.close())
    return closePromise
  }
  return append
}

async function createEvidenceAppender(workspace, evidencePath) {
  const workspaceLexical = resolve(workspace)
  const workspaceReal = await realpath(workspaceLexical)
  const evidenceLexical = resolve(evidencePath)
  const parentLexical = dirname(evidenceLexical)
  if (contained(workspaceLexical, parentLexical)) {
    throw new TypeError('evidence parent must be outside the workspace')
  }
  await mkdir(parentLexical, { recursive: true })
  const parentReal = await realpath(parentLexical)
  if (contained(workspaceReal, parentReal)) {
    throw new TypeError('evidence parent must be outside the real workspace')
  }
  const physicalEvidencePath = join(parentReal, basename(evidenceLexical))
  const handle = await open(physicalEvidencePath, 'ax')
  return createDurableAppender(handle)
}

async function createGuardPlugin(options = {}) {
  const workspace = options.workspace ?? options.workspaceRoot
  const evidencePath = options.evidencePath
  if (typeof workspace !== 'string' || workspace.length === 0) throw new TypeError('workspace is required')
  if (typeof evidencePath !== 'string' || evidencePath.length === 0) throw new TypeError('evidencePath is required')
  const writes = allowlistSet(options.writeAllowlist ?? [])
  const append = await createEvidenceAppender(workspace, evidencePath)

  const before = async (input, output) => {
    const tool = input?.tool
    let relativePath = null
    try {
      if (typeof tool !== 'string' || !ALLOWED_TOOLS.has(tool)) throw new GuardDeniedError('unknown tool')
      if (!plainObject(output) || !plainObject(output.args)) throw new GuardDeniedError('arguments must be an object')
      validateToolArguments(tool, output.args)

      if (tool === 'read') {
        const resolved = await existingReadTarget(workspace, output.args.filePath)
        relativePath = relative(resolve(workspace), resolved.followed).replaceAll('\\', '/')
        output.args.filePath = resolved.followed
      } else if (tool === 'glob' || tool === 'grep') {
        const requested = output.args.path ?? workspace
        const resolved = await existingSearchRoot(workspace, requested)
        relativePath = relative(resolve(workspace), resolved.followed).replaceAll('\\', '/') || '.'
        output.args.path = resolved.followed
      } else if (tool === 'edit') {
        const resolved = await existingReadTarget(workspace, output.args.filePath)
        if (!resolved.followed || !(await lstat(resolved.followed)).isFile()) {
          throw new GuardDeniedError('edit target is not an existing regular file')
        }
        const relative = relativePathFor(resolve(workspace), resolved.followed)
        if (!writes.has(pathKey(relative))) throw new GuardDeniedError('edit target is not on the exact write allowlist')
        relativePath = relative
        output.args.filePath = resolved.followed
      }
      await append(makeEvent(input, tool, 'allow', 'within_contract', relativePath))
    } catch (error) {
      const denial = error instanceof GuardDeniedError ? error : new GuardDeniedError('invalid path or argument')
      try {
        await append(makeEvent(input, tool, 'deny', denial.message.replace(/^BenchMe guard denied tool execution: /, '')))
      } catch {
        throw new GuardDeniedError('evidence append failed')
      }
      throw denial
    }
  }
  before.close = append.close

  return { 'tool.execute.before': before }
}

function relativePathFor(root, target) {
  return relative(root, target).replaceAll('\\', '/') || '.'
}

function environmentAllowlist() {
  const raw = process.env.BENCHME_OPENCODE_WRITE_ALLOWLIST
  if (!raw) return []
  try {
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) throw new Error('not an array')
    return parsed
  } catch {
    throw new TypeError('BENCHME_OPENCODE_WRITE_ALLOWLIST must be a JSON array')
  }
}

export default async function BenchmeGuard(context = {}, loadOptions = {}) {
  const contextOptions = context && typeof context === 'object' ? context : {}
  const standardOptions = loadOptions && typeof loadOptions === 'object' ? loadOptions : {}
  const has = (object, key) => Object.prototype.hasOwnProperty.call(object, key)
  const workspace = has(standardOptions, 'workspace')
    ? standardOptions.workspace
    : contextOptions.workspace ?? contextOptions.workspaceRoot ?? process.env.BENCHME_OPENCODE_WORKSPACE ?? contextOptions.directory ?? '/workspace'
  const evidencePath = has(standardOptions, 'evidence')
    ? standardOptions.evidence
    : has(standardOptions, 'evidencePath')
      ? standardOptions.evidencePath
      : contextOptions.evidence ?? contextOptions.evidencePath ?? process.env.BENCHME_OPENCODE_EVIDENCE ?? '/evidence/guard-events.jsonl'
  const writeAllowlist = has(standardOptions, 'writeAllowlist')
    ? standardOptions.writeAllowlist
    : contextOptions.writeAllowlist ?? environmentAllowlist()
  return createGuardPlugin({ workspace, evidencePath, writeAllowlist })
}
