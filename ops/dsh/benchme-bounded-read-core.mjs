import { createHash } from 'node:crypto'
import {
  chmod,
  lstat,
  mkdtemp,
  readFile,
  realpath,
  rename,
  rm,
  writeFile,
} from 'node:fs/promises'
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path'

export const BOUNDED_READ_LIMITS = Object.freeze({
  maxSearchMatches: 40,
  maxSearchMatchesPerSession: 40,
  maxViewLines: 200,
  maxReturnedLines: 800,
  maxReturnedChars: 40000,
})

const CONTRACT_KEYS = [
  'changed_region_excerpts',
  'schema_version',
  'source_paths',
  'target_line_counts',
  'target_paths',
]
const PATH_FORBIDDEN = new Set(['.env', '.git', '.hg', '.svn', '__pycache__', 'credentials', 'oracle', 'test', 'tests'])

function assertRecord(value, label) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    throw new TypeError(`${label} must be an object`)
  }
  return value
}

function validateRelativePath(value, label = 'path') {
  if (typeof value !== 'string' || value.length === 0 || value.includes('\\') || isAbsolute(value) || /^[A-Za-z]:/.test(value)) {
    throw new TypeError(`${label} must be a relative POSIX path`)
  }
  const parts = value.split('/')
  if (parts.some((part) => part.length === 0 || part === '.' || part === '..' || PATH_FORBIDDEN.has(part.toLowerCase()) || part.startsWith('.'))) {
    throw new TypeError(`${label} contains a forbidden path component`)
  }
  return value
}

function validatePositiveInteger(value, label) {
  if (!Number.isInteger(value) || value < 1) throw new TypeError(`${label} must be a positive integer`)
  return value
}

function validateExcerpt(value) {
  assertRecord(value, 'changed_region_excerpt')
  if (Object.keys(value).sort().join(',') !== 'end_line,path,start_line,text') {
    throw new TypeError('changed_region_excerpt schema mismatch')
  }
  validateRelativePath(value.path, 'changed_region_excerpt.path')
  validatePositiveInteger(value.start_line, 'changed_region_excerpt.start_line')
  validatePositiveInteger(value.end_line, 'changed_region_excerpt.end_line')
  if (value.end_line < value.start_line || value.end_line - value.start_line + 1 > BOUNDED_READ_LIMITS.maxViewLines) {
    throw new TypeError('changed_region_excerpt range exceeds 200 lines')
  }
  if (typeof value.text !== 'string' || value.text.length === 0) throw new TypeError('changed_region_excerpt.text must be nonempty')
  return {
    path: value.path,
    start_line: value.start_line,
    end_line: value.end_line,
    text: value.text,
  }
}

export function validateBoundedReadContract(value) {
  assertRecord(value, 'bounded-read contract')
  if (Object.keys(value).sort().join(',') !== CONTRACT_KEYS.slice().sort().join(',')) {
    throw new TypeError('bounded-read contract schema mismatch')
  }
  if (value.schema_version !== 1) throw new TypeError('bounded-read contract schema_version must be 1')
  if (!Array.isArray(value.source_paths) || value.source_paths.length === 0) throw new TypeError('source_paths must be nonempty')
  const sourcePaths = value.source_paths.map((path) => validateRelativePath(path, 'source_paths[]'))
  if (new Set(sourcePaths).size !== sourcePaths.length) throw new TypeError('source_paths must be unique')
  if (!Array.isArray(value.target_paths) || value.target_paths.length === 0) throw new TypeError('target_paths must be nonempty')
  const targetPaths = value.target_paths.map((path) => validateRelativePath(path, 'target_paths[]'))
  if (new Set(targetPaths).size !== targetPaths.length) throw new TypeError('target_paths must be unique')
  if (targetPaths.some((path) => !sourcePaths.includes(path))) throw new TypeError('target_paths must be source_paths')
  assertRecord(value.target_line_counts, 'target_line_counts')
  if (Object.keys(value.target_line_counts).sort().join(',') !== sourcePaths.slice().sort().join(',')) {
    throw new TypeError('target_line_counts must cover exactly source_paths')
  }
  for (const path of sourcePaths) validatePositiveInteger(value.target_line_counts[path], `target_line_counts[${path}]`)
  if (!Array.isArray(value.changed_region_excerpts)) throw new TypeError('changed_region_excerpts must be an array')
  const excerpts = value.changed_region_excerpts.map(validateExcerpt)
  if (excerpts.some((excerpt) => !sourcePaths.includes(excerpt.path))) throw new TypeError('excerpt path is not source-only')
  return {
    schema_version: 1,
    source_paths: sourcePaths,
    target_paths: targetPaths,
    target_line_counts: Object.fromEntries(sourcePaths.map((path) => [path, value.target_line_counts[path]])),
    changed_region_excerpts: excerpts,
  }
}

function splitLines(text) {
  const lines = text.split(/\r?\n/)
  if (lines.at(-1) === '') lines.pop()
  return lines
}

function sha256(text) {
  return createHash('sha256').update(text, 'utf8').digest('hex')
}

function countExact(text, needle) {
  let count = 0
  let offset = 0
  while (true) {
    const index = text.indexOf(needle, offset)
    if (index < 0) return count
    count += 1
    offset = index + needle.length
  }
}

function errorMessage(error) {
  return error instanceof Error ? error.message : String(error)
}

export class BoundedReadController {
  static async open(workspaceRoot, contract) {
    const normalized = validateBoundedReadContract(contract)
    const root = resolve(workspaceRoot)
    const rootInfo = await lstat(root)
    if (!rootInfo.isDirectory() || rootInfo.isSymbolicLink()) throw new TypeError('workspace root must be a regular directory')
    const realRoot = await realpath(root)
    const controller = new BoundedReadController(root, realRoot, normalized)
    for (const path of normalized.source_paths) {
      const file = await controller.#resolveFile(path)
      const lines = splitLines(await readFile(file, 'utf8'))
      if (lines.length !== normalized.target_line_counts[path]) {
        throw new TypeError(`line count mismatch for ${path}`)
      }
    }
    for (const excerpt of normalized.changed_region_excerpts) {
      const file = await controller.#resolveFile(excerpt.path)
      const lines = splitLines(await readFile(file, 'utf8'))
      if (excerpt.end_line > lines.length || lines.slice(excerpt.start_line - 1, excerpt.end_line).join('\n') !== excerpt.text) {
        throw new TypeError(`changed region excerpt mismatch for ${excerpt.path}`)
      }
    }
    return controller
  }

  #root
  #realRoot
  #contract
  #metrics = {
    assistant_chunks: null,
    edit_count: 0,
    finish_count: 0,
    read_calls: 0,
    read_chars: 0,
    read_lines: 0,
    search_matches: 0,
    tool_result_bytes: 0,
    truncated_results: 0,
  }
  #finished = false

  constructor(root, realRoot, contract) {
    this.#root = root
    this.#realRoot = realRoot
    this.#contract = contract
  }

  #record(value) {
    this.#metrics.tool_result_bytes += Buffer.byteLength(JSON.stringify(value), 'utf8')
    return value
  }

  #truncation(value, reason) {
    this.#metrics.truncated_results += 1
    return { ...value, truncated: true, truncation_reason: reason }
  }

  #assertRequestObject(value, name, keys) {
    assertRecord(value, name)
    if (Object.keys(value).sort().join(',') !== keys.slice().sort().join(',')) throw new TypeError(`${name} schema mismatch`)
  }

  async #resolveFile(path) {
    validateRelativePath(path)
    if (!this.#contract.source_paths.includes(path)) throw new TypeError('path is not in the source allowlist')
    const full = resolve(this.#root, ...path.split('/'))
    const relativePath = relative(this.#realRoot, full)
    if (relativePath === '..' || relativePath.startsWith(`..${sep}`) || isAbsolute(relativePath)) throw new TypeError('path escaped workspace')
    const info = await lstat(full)
    if (info.isSymbolicLink() || !info.isFile()) throw new TypeError('source path must be a regular file, not a symlink')
    const parentReal = await realpath(dirname(full))
    const parentRelative = relative(this.#realRoot, parentReal)
    if (parentRelative === '..' || parentRelative.startsWith(`..${sep}`) || isAbsolute(parentRelative)) throw new TypeError('source parent escaped workspace')
    const fileReal = await realpath(full)
    const fileRelative = relative(this.#realRoot, fileReal)
    if (fileRelative === '..' || fileRelative.startsWith(`..${sep}`) || isAbsolute(fileRelative)) throw new TypeError('source file escaped workspace')
    return full
  }

  async sourceView(args) {
    this.#assertRequestObject(args, 'source_view', ['end_line', 'path', 'start_line'])
    validatePositiveInteger(args.start_line, 'start_line')
    validatePositiveInteger(args.end_line, 'end_line')
    if (args.end_line < args.start_line) throw new TypeError('end_line must not precede start_line')
    this.#metrics.read_calls += 1
    const file = await this.#resolveFile(args.path)
    const lines = splitLines(await readFile(file, 'utf8'))
    const requestedEnd = Math.min(args.end_line, lines.length)
    const perCallEnd = Math.min(requestedEnd, args.start_line + BOUNDED_READ_LIMITS.maxViewLines - 1)
    let reason = args.end_line > perCallEnd ? 'per_call_line_cap' : null
    const output = []
    for (let lineNumber = args.start_line; lineNumber <= perCallEnd; lineNumber += 1) {
      if (this.#metrics.read_lines >= BOUNDED_READ_LIMITS.maxReturnedLines) {
        reason = 'session_line_cap'
        break
      }
      const text = lines[lineNumber - 1]
      if (this.#metrics.read_chars + text.length > BOUNDED_READ_LIMITS.maxReturnedChars) {
        reason = 'session_char_cap'
        break
      }
      output.push({ line: lineNumber, text })
      this.#metrics.read_lines += 1
      this.#metrics.read_chars += text.length
    }
    if (args.end_line > lines.length && !reason) reason = 'end_of_file'
    const result = { path: args.path, start_line: args.start_line, end_line: args.end_line, lines: output, truncated: Boolean(reason) }
    return this.#record(reason ? this.#truncation(result, reason) : result)
  }

  async sourceSearch(args) {
    assertRecord(args, 'source_search')
    if (Object.keys(args).some((key) => !['path', 'query'].includes(key))) throw new TypeError('source_search schema mismatch')
    if (typeof args.query !== 'string' || args.query.trim().length === 0 || args.query.length > 256) throw new TypeError('query must be 1..256 characters')
    const path = args.path ?? null
    if (path !== null) validateRelativePath(path, 'path')
    if (path !== null && !this.#contract.source_paths.includes(path)) throw new TypeError('path is not in the source allowlist')
    this.#metrics.read_calls += 1
    const paths = path === null ? this.#contract.source_paths : [path]
    const matches = []
    let reason = null
    for (const path of paths) {
      const file = await this.#resolveFile(path)
      const lines = splitLines(await readFile(file, 'utf8'))
      for (let index = 0; index < lines.length; index += 1) {
        if (!lines[index].includes(args.query)) continue
        if (matches.length >= BOUNDED_READ_LIMITS.maxSearchMatches) {
          reason = 'search_match_cap'
          break
        }
        if (this.#metrics.search_matches >= BOUNDED_READ_LIMITS.maxSearchMatchesPerSession) {
          reason = 'session_search_match_cap'
          break
        }
        if (this.#metrics.read_lines >= BOUNDED_READ_LIMITS.maxReturnedLines) {
          reason = 'session_line_cap'
          break
        }
        if (this.#metrics.read_chars + lines[index].length > BOUNDED_READ_LIMITS.maxReturnedChars) {
          reason = 'session_char_cap'
          break
        }
        matches.push({ path, line: index + 1, text: lines[index] })
        this.#metrics.search_matches += 1
        this.#metrics.read_lines += 1
        this.#metrics.read_chars += lines[index].length
      }
      if (reason) break
    }
    const result = { query: args.query, path, matches, truncated: Boolean(reason) }
    return this.#record(reason ? this.#truncation(result, reason) : result)
  }

  async sourceEdit(args) {
    this.#assertRequestObject(args, 'source_edit', ['new_text', 'old_text', 'path'])
    validateRelativePath(args.path)
    if (!this.#contract.target_paths.includes(args.path)) throw new TypeError('path is not in the edit allowlist')
    if (typeof args.old_text !== 'string' || args.old_text.length === 0) throw new TypeError('old_text must be nonempty')
    if (typeof args.new_text !== 'string') throw new TypeError('new_text must be a string')
    const file = await this.#resolveFile(args.path)
    const before = await readFile(file, 'utf8')
    const occurrences = countExact(before, args.old_text)
    if (occurrences !== 1) throw new TypeError(`edit anchor must occur exactly once, got ${occurrences}`)
    const offset = before.indexOf(args.old_text)
    const after = before.slice(0, offset) + args.new_text + before.slice(offset + args.old_text.length)
    const mode = (await lstat(file)).mode
    const temporaryDirectory = await mkdtemp(join(dirname(file), '.benchme-bounded-edit-'))
    const temporaryFile = join(temporaryDirectory, 'replacement')
    try {
      await writeFile(temporaryFile, after, 'utf8')
      await chmod(temporaryFile, mode & 0o777)
      await rename(temporaryFile, file)
    } catch (error) {
      throw new Error(`atomic edit failed: ${errorMessage(error)}`)
    } finally {
      await rm(temporaryDirectory, { recursive: true, force: true })
    }
    this.#metrics.edit_count += 1
    return this.#record({
      status: 'applied',
      path: args.path,
      occurrences,
      bytes_written: Buffer.byteLength(after, 'utf8'),
      new_sha256: sha256(after),
      edit_count: this.#metrics.edit_count,
    })
  }

  telemetry() {
    return { ...this.#metrics }
  }

  async finishEdit(exec) {
    if (this.#finished) throw new Error('finish_edit may be called only once')
    if (this.#metrics.edit_count === 0) throw new Error('finish_edit requires a nonempty edit')
    this.#finished = true
    this.#metrics.finish_count += 1
    exec.concludeTurn()
    let payload = null
    let resultBytes = 0
    for (let attempt = 0; attempt < 8; attempt += 1) {
      payload = {
        status: 'finished',
        receipt: 'compact',
        telemetry: { ...this.#metrics, tool_result_bytes: this.#metrics.tool_result_bytes + resultBytes },
      }
      const nextBytes = Buffer.byteLength(JSON.stringify(payload), 'utf8')
      if (nextBytes === resultBytes) break
      resultBytes = nextBytes
    }
    this.#metrics.tool_result_bytes += resultBytes
    payload.telemetry.tool_result_bytes = this.#metrics.tool_result_bytes
    return payload
  }
}
