import { defineTool } from '@deepseek-ai/dsh-tools'
import { createPreStepLimiter, finishEdit, finishSemanticEdit } from './benchme-budget-core.mjs'
import { BoundedReadController } from './benchme-bounded-read-core.mjs'
import { readFile } from 'node:fs/promises'

export const name = 'benchme-budget'
export const inject = ['tools']

export function apply(ctx, config) {
  ctx.on('agent/pre-step', createPreStepLimiter(config.maxSteps))
  const family = config.family ?? process.env.BENCHME_DSH_FAMILY ?? 'alternate'
  if (config.boundedRead === true) {
    if (family !== 'alternate') throw new TypeError('bounded-read treatment is alternate-only')
    let controllerPromise
    const controller = () => {
      controllerPromise ??= (async () => {
        const contractPath = process.env.BENCHME_BOUNDED_READ_CONTRACT ?? '/evidence/bounded-read.json'
        const contract = JSON.parse(await readFile(contractPath, 'utf8'))
        return BoundedReadController.open('/workspace', contract)
      })()
      return controllerPromise
    }
    ctx.tools.register(defineTool({
      name: 'source_search',
      description: 'Search literal source symbols in the controller allowlist. Results are line-bounded and budgeted.',
      parameters: {
        query: { type: 'string' },
        path: { type: 'string' },
      },
      output: {
        schema: {
          type: 'object',
          additionalProperties: false,
          properties: {
            query: { type: 'string' },
            path: { oneOf: [{ type: 'string' }, { type: 'null' }] },
            matches: { type: 'array' },
            truncated: { type: 'boolean' },
            truncation_reason: { oneOf: [{ type: 'string' }, { type: 'null' }] },
          },
        },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
      },
      async execute(args) {
        return (await controller()).sourceSearch(args)
      },
    }))
    ctx.tools.register(defineTool({
      name: 'source_view',
      description: 'View an explicit source path and line range, capped at 200 lines and the session source budget.',
      parameters: {
        path: { type: 'string' },
        start_line: { type: 'integer' },
        end_line: { type: 'integer' },
      },
      output: {
        schema: {
          type: 'object',
          additionalProperties: false,
          properties: {
            path: { type: 'string' },
            start_line: { type: 'integer' },
            end_line: { type: 'integer' },
            lines: { type: 'array' },
            truncated: { type: 'boolean' },
            truncation_reason: { oneOf: [{ type: 'string' }, { type: 'null' }] },
          },
        },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
      },
      async execute(args) {
        return (await controller()).sourceView(args)
      },
    }))
    ctx.tools.register(defineTool({
      name: 'source_edit',
      description: 'Apply one deterministic exact replacement to an allowlisted target file. Returns only a compact receipt.',
      parameters: {
        path: { type: 'string' },
        old_text: { type: 'string' },
        new_text: { type: 'string' },
      },
      output: {
        schema: {
          type: 'object',
          additionalProperties: false,
          properties: {
            status: { type: 'string', enum: ['applied'] },
            path: { type: 'string' },
            occurrences: { type: 'integer' },
            bytes_written: { type: 'integer' },
            new_sha256: { type: 'string' },
            edit_count: { type: 'integer' },
          },
        },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
      },
      async execute(args) {
        return (await controller()).sourceEdit(args)
      },
    }))
    ctx.tools.register(defineTool({
      name: 'finish_edit',
      description: 'Call exactly once after the minimal source edit to submit a compact telemetry receipt and end the session.',
      parameters: {},
      output: {
        schema: {
          type: 'object',
          additionalProperties: false,
          properties: {
            status: { type: 'string', enum: ['finished'] },
            receipt: { type: 'string', enum: ['compact'] },
            telemetry: {
              type: 'object',
              additionalProperties: false,
              properties: {
                assistant_chunks: { oneOf: [{ type: 'integer' }, { type: 'null' }] },
                edit_count: { type: 'integer' },
                finish_count: { type: 'integer' },
                read_calls: { type: 'integer' },
                read_chars: { type: 'integer' },
                read_lines: { type: 'integer' },
                search_matches: { type: 'integer' },
                tool_result_bytes: { type: 'integer' },
                truncated_results: { type: 'integer' },
              },
            },
            bounded_read_snapshot: {
              type: 'object',
              additionalProperties: false,
              properties: {
                schema_version: { type: 'integer' },
                session_id: { type: 'string' },
                contract_sha256: { type: 'string' },
                spec_prompt_sha256: { type: 'string' },
                dsh_task_prompt_sha256: { type: 'string' },
                snapshot_sha256: { type: 'string' },
                counters: {
                  type: 'object',
                  additionalProperties: false,
                  properties: {
                    search_matches: { type: 'integer' },
                    truncated_results: { type: 'integer' },
                    tool_result_bytes: { type: 'integer' },
                    assistant_chunks: { oneOf: [{ type: 'integer' }, { type: 'null' }] },
                    read_calls: { type: 'integer' },
                    read_lines: { type: 'integer' },
                    read_chars: { type: 'integer' },
                    edit_count: { type: 'integer' },
                    finish_count: { type: 'integer' },
                  },
                },
              },
            },
          },
        },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
      },
      async execute(_args, exec) {
        return (await controller()).finishEdit(exec)
      },
    }))
    return
  }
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
