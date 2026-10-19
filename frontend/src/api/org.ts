import { api } from '@/api/client'

export type UserRole = 'admin' | 'member'

export type Member = {
  id: string
  username: string
  role: UserRole
  org_id: string | null
}

export type Org = {
  id: string
  name: string
  members: Member[]
}

export const orgApi = {
  get: () => api.get<Org>('/org'),
  create: (name: string) => api.post<Org>('/org', { name }),
  addMember: (username: string) => api.post<Member>('/org/members', { username }),
  setRole: (memberId: string, role: UserRole) =>
    api.patch<Member>(`/org/members/${memberId}`, { role }),
  removeMember: (memberId: string) => api.delete<void>(`/org/members/${memberId}`),
}
