import { api } from '@/api/client'

export type OrgSettings = {
  org_id: string
  image_api_base_url: string
  image_api_key: string
  image_models: string[]
  default_image_model: string
  planner_model: string
}

export type OrgModels = {
  models: string[]
  default_model: string
  planner_model: string
}

export const settingsApi = {
  get: () => api.get<OrgSettings>('/settings'),
  update: (body: Partial<OrgSettings>) => api.put<OrgSettings>('/settings', body),
  models: () => api.get<OrgModels>('/settings/models'),
}
