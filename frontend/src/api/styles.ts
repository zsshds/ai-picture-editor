import { api } from '@/api/client'

export type Style = {
  id: string
  name: string
  prompt: string
}

export type StyleInput = { name: string; prompt: string }

export const stylesApi = {
  list: () => api.get<Style[]>('/styles'),
  create: (body: StyleInput) => api.post<Style>('/styles', body),
  update: (id: string, body: StyleInput) => api.put<Style>(`/styles/${id}`, body),
  remove: (id: string) => api.delete<void>(`/styles/${id}`),
}
