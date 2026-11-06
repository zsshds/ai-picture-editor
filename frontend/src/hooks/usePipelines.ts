import { useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { pipelinesApi, type PipelineInput, type PipelineSummary } from '@/api/pipelines'
import { isTerminal } from '@/api/runs'

const LIST_KEY = ['pipelines']
const detailKey = (id: string) => ['pipeline', id]
const active = (item: PipelineSummary) => !isTerminal(item.run.status) || item.running > 0

export function usePipelines() {
  return useQuery({
    queryKey: LIST_KEY,
    queryFn: pipelinesApi.list,
    refetchInterval: (query) => query.state.data?.some(active) ? 5000 : false,
  })
}

export function usePipeline(id: string, offset: number) {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: [...detailKey(id), offset],
    queryFn: () => pipelinesApi.get(id, offset),
    refetchInterval: (current) => current.state.data && active(current.state.data) ? 1500 : false,
  })
  const finished = query.data ? !active(query.data) : false

  useEffect(() => {
    if (!finished) return
    void queryClient.invalidateQueries({ queryKey: LIST_KEY })
    void queryClient.invalidateQueries({ queryKey: ['assets'] })
  }, [finished, id, queryClient])

  return query
}

export function useCreatePipeline() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: PipelineInput) => pipelinesApi.create(input),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: LIST_KEY }),
  })
}

export function useCancelPipeline(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => pipelinesApi.cancel(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: detailKey(id) })
      void queryClient.invalidateQueries({ queryKey: LIST_KEY })
    },
  })
}
