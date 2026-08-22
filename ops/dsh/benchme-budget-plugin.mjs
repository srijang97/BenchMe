import { defineTool } from '@deepseek-ai/dsh-tools'
import { createPreStepLimiter, finishEdit } from './benchme-budget-core.mjs'

export const name = 'benchme-budget'
export const inject = ['tools']

export function apply(ctx, config) {
  ctx.on('agent/pre-step', createPreStepLimiter(config.maxSteps))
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
