import type { Asset } from '@/api/assets'
import { api } from '@/api/client'
import type { GenerateInput, Run, RunStatus } from '@/api/runs'

export type PipelineInput = GenerateInput & { name: string }

export type PipelineSummary = {
  run: Run
  name: string
  total: number
  succeeded: number
  failed: number
  canceled: number
  running: number
  queued: number
  created_at: string
}

export type PipelineItem = {
  index: number
  run_id: string
  status: RunStatus
  error: string | null
  output: Asset | null
}

export type Pipeline = PipelineSummary & {
  input: PipelineInput
  references: Asset[]
  items: PipelineItem[]
  offset: number
  limit: number
}

export const pipelinesApi = {
  create: (input: PipelineInput) => api.post<PipelineSummary>('/pipelines', input),
  list: () => api.get<PipelineSummary[]>('/pipelines'),
  get: (id: string, offset = 0, limit = 48) =>
    api.get<Pipeline>(`/pipelines/${id}?offset=${offset}&limit=${limit}`),
  cancel: (id: string) => api.post<PipelineSummary>(`/pipelines/${id}/cancel`),
}
