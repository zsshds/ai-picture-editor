import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { stylesApi, type StyleInput } from '@/api/styles'

const STYLES_KEY = ['styles']

/** 组织共享的风格预设，全员可见，管理员维护。 */
export function useStyles(enabled = true) {
  const query = useQuery({
    queryKey: STYLES_KEY,
    queryFn: () => stylesApi.list(),
    enabled,
  })
  return { styles: query.data ?? [], isLoading: query.isPending }
}

export function useStyleMutations() {
  const queryClient = useQueryClient()
  const refresh = () => queryClient.invalidateQueries({ queryKey: STYLES_KEY })

  const create = useMutation({ mutationFn: (body: StyleInput) => stylesApi.create(body), onSuccess: refresh })
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: StyleInput }) => stylesApi.update(id, body),
    onSuccess: refresh,
  })
  const remove = useMutation({ mutationFn: (id: string) => stylesApi.remove(id), onSuccess: refresh })

  return { create, update, remove }
}
