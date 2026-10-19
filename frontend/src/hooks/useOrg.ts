import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { orgApi, type Org, type UserRole } from '@/api/org'

const ORG_KEY = ['org']

export function useOrg() {
  const query = useQuery({ queryKey: ORG_KEY, queryFn: () => orgApi.get() })
  return { org: query.data ?? null, isLoading: query.isPending }
}

export function useOrgMutations() {
  const queryClient = useQueryClient()
  const refresh = () => queryClient.invalidateQueries({ queryKey: ORG_KEY })

  const createOrg = useMutation({
    mutationFn: (name: string) => orgApi.create(name),
    onSuccess: (org: Org) => {
      queryClient.setQueryData(ORG_KEY, org)
      // 换了组织，模型设置与风格都要重取
      queryClient.invalidateQueries({ queryKey: ['org-models'] })
      queryClient.invalidateQueries({ queryKey: ['styles'] })
      queryClient.invalidateQueries({ queryKey: ['auth', 'me'] })
    },
  })
  const addMember = useMutation({
    mutationFn: (username: string) => orgApi.addMember(username),
    onSuccess: refresh,
  })
  const setRole = useMutation({
    mutationFn: ({ memberId, role }: { memberId: string; role: UserRole }) =>
      orgApi.setRole(memberId, role),
    onSuccess: refresh,
  })
  const removeMember = useMutation({
    mutationFn: (memberId: string) => orgApi.removeMember(memberId),
    onSuccess: refresh,
  })

  return { createOrg, addMember, setRole, removeMember }
}
