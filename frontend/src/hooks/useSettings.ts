import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { settingsApi, type OrgSettings } from '@/api/settings'

const SETTINGS_KEY = ['org-settings']
const MODELS_KEY = ['org-models']

/** 组织模型设置，含明文 API Key，仅管理员可读写。 */
export function useOrgSettings(enabled = true) {
  const query = useQuery({
    queryKey: SETTINGS_KEY,
    queryFn: () => settingsApi.get(),
    enabled,
  })
  return { settings: query.data ?? null, isLoading: query.isPending }
}

export function useUpdateSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Partial<OrgSettings>) => settingsApi.update(body),
    onSuccess: (data) => {
      queryClient.setQueryData(SETTINGS_KEY, data)
      // 模型列表变化会影响创作页的选项
      queryClient.invalidateQueries({ queryKey: MODELS_KEY })
    },
  })
}

/** 创作页可用的生图模型，成员可见。 */
export function useOrgModels() {
  const query = useQuery({ queryKey: MODELS_KEY, queryFn: () => settingsApi.models() })
  return {
    models: query.data?.models ?? [],
    defaultModel: query.data?.default_model ?? '',
    isLoading: query.isPending,
  }
}

/** 从图像服务拉取可用模型列表（管理员） */
export function useRemoteModels() {
  return useMutation({
    mutationFn: (body?: { base_url?: string; api_key?: string }) =>
      settingsApi.remoteModels(body),
  })
}
