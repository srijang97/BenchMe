export function createPreStepLimiter(maxSteps) {
  if (!Number.isInteger(maxSteps) || maxSteps <= 0) {
    throw new TypeError('maxSteps must be a positive integer')
  }

  const admittedByAgent = new WeakMap()
  return async function preStepLimiter({ agent }, next) {
    const admitted = admittedByAgent.get(agent) ?? 0
    if (admitted >= maxSteps) {
      return { kind: 'reject' }
    }

    const decision = await next()
    if (decision.kind === 'enter') {
      admittedByAgent.set(agent, admitted + 1)
    }
    return decision
  }
}

export function finishEdit(exec) {
  exec.concludeTurn()
  return 'Edit submitted.'
}

const SEMANTIC_CONFIDENCE = new Set(['high', 'medium', 'low'])
const SEMANTIC_PLACEHOLDERS = new Set(['n/a', 'na', 'unknown', 'none', 'same'])

export function validateSemanticClaim(args) {
  if (args === null || typeof args !== 'object' || Array.isArray(args)) {
    throw new TypeError('semantic claim must be an object')
  }
  const keys = Object.keys(args).sort()
  if (keys.join(',') !== 'confidence,distinguishing_input,why_wrong') {
    throw new TypeError('semantic claim requires exactly why_wrong, distinguishing_input, and confidence')
  }
  for (const field of ['why_wrong', 'distinguishing_input']) {
    if (typeof args[field] !== 'string' || args[field].trim().length === 0) {
      throw new TypeError(`${field} must be nonempty`)
    }
    if (SEMANTIC_PLACEHOLDERS.has(args[field].trim().toLowerCase())) {
      throw new TypeError(`${field} must be concrete`)
    }
  }
  if (!SEMANTIC_CONFIDENCE.has(args.confidence)) {
    throw new TypeError('confidence must be high, medium, or low')
  }
  return {
    why_wrong: args.why_wrong.trim(),
    distinguishing_input: args.distinguishing_input.trim(),
    confidence: args.confidence,
  }
}

export function finishSemanticEdit(exec, args) {
  const claim = validateSemanticClaim(args)
  exec.concludeTurn()
  return claim
}
