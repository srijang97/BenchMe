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
