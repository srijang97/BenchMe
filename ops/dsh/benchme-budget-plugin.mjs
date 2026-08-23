import { defineTool } from '@deepseek-ai/dsh-tools'
import { createPreStepLimiter, finishEdit, finishSemanticEdit } from './benchme-budget-core.mjs'

export const name = 'benchme-budget'
export const inject = ['tools']

export function apply(ctx, config) {
  ctx.on('agent/pre-step', createPreStepLimiter(config.maxSteps))
  const family = config.family ?? process.env.BENCHME_DSH_FAMILY ?? 'alternate'
  if (family === 'semantic') {
    ctx.tools.register(defineTool({
      name: 'finish_semantic_edit',
      description: 'Call exactly once after inspecting the final virtual region files to submit a semantic edit claim and end the session.',
      parameters: {
        why_wrong: { type: 'string' },
        distinguishing_input: { type: 'string' },
        confidence: { type: 'string', enum: ['high', 'medium', 'low'] },
      },
      output: {
        schema: {
          type: 'object',
          additionalProperties: false,
          properties: {
            why_wrong: { type: 'string' },
            distinguishing_input: { type: 'string' },
            confidence: { type: 'string', enum: ['high', 'medium', 'low'] },
          },
        },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
      },
      async execute(args, exec) {
        return finishSemanticEdit(exec, args)
      },
    }))
    return
  }
  if (family !== 'alternate') {
    throw new TypeError('family must be alternate or semantic')
  }
  ctx.tools.register(defineTool({
    name: 'finish_edit',
    description: 'Call exactly once after inspecting the final target file to submit the completed edit and end the session.',
    parameters: {},
    output: {
      schema: { type: 'string' },
      render: (_args, value) => [{ type: 'text', text: value }],
    },
    async execute(_args, exec) {
      return finishEdit(exec)
    },
  }))
}
