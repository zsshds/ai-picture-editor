import { useState, type ReactNode } from 'react'

import type { Member, UserRole } from '@/api/org'
import type { Style } from '@/api/styles'
import { errorMessage, useCurrentUser } from '@/hooks/useAuth'
import { useOrg, useOrgMutations } from '@/hooks/useOrg'
import { useOrgSettings, useRemoteModels, useUpdateSettings } from '@/hooks/useSettings'
import { useStyles, useStyleMutations } from '@/hooks/useStyles'
import { toast } from '@/stores/toasts'

export default function SettingsPage() {
  const { isAdmin } = useCurrentUser()

  return (
    <div className="mx-auto max-w-3xl px-8 py-10">
      <h1 className="text-ink mb-6 text-2xl font-semibold tracking-tight">设置</h1>

      <OrgSection isAdmin={isAdmin} />
      <StyleSection isAdmin={isAdmin} />
      {isAdmin && <ModelSection />}
    </div>
  )
}

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="border-line bg-paper shadow-panel rounded-panel mb-6 border p-6">
      <h2 className="text-ink text-base font-semibold">{title}</h2>
      {hint && <p className="text-faint mt-0.5 text-xs">{hint}</p>}
      <div className="mt-4">{children}</div>
    </section>
  )
}

const inputClass =
  'border-line focus:border-brand rounded-control w-full border px-3 py-2 text-sm outline-none'
const secondaryButtonClass =
  'border-line text-ink hover:bg-soft rounded-control border px-3 py-2 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40'
const linkButtonClass =
  'text-muted hover:text-ink rounded-chip px-2 py-1 text-xs transition-colors hover:bg-soft'

function RoleBadge({ role }: { role: UserRole }) {
  return role === 'admin' ? (
    <span className="bg-brand-soft text-brand-strong rounded-chip px-2 py-0.5 text-xs font-medium">
      管理员
    </span>
  ) : (
    <span className="bg-soft text-muted rounded-chip px-2 py-0.5 text-xs">成员</span>
  )
}

function OrgSection({ isAdmin }: { isAdmin: boolean }) {
  const { org, isLoading } = useOrg()
  const { createOrg, addMember, setRole, removeMember } = useOrgMutations()
  const [newName, setNewName] = useState('')
  const [newUsername, setNewUsername] = useState('')

  let body: ReactNode
  if (isLoading) {
    body = <p className="text-faint text-sm">加载中…</p>
  } else if (!org) {
    body = <p className="text-faint text-sm">尚未加入任何组织</p>
  } else {
    body = (
      <>
        <ul className="divide-line divide-y">
          {org.members.map((member) => (
            <MemberRow
              key={member.id}
              member={member}
              isAdmin={isAdmin}
              onToggleRole={() =>
                setRole.mutate(
                  { memberId: member.id, role: member.role === 'admin' ? 'member' : 'admin' },
                  { onSuccess: () => toast('已更新身份'), onError: (error) => toast(errorMessage(error), 'danger') },
                )
              }
              onRemove={() =>
                removeMember.mutate(member.id, {
                  onSuccess: () => toast('已移出组织'),
                  onError: (error) => toast(errorMessage(error), 'danger'),
                })
              }
            />
          ))}
        </ul>

        {isAdmin && (
          <form
            className="mt-4 flex gap-2"
            onSubmit={(event) => {
              event.preventDefault()
              const username = newUsername.trim()
              if (!username) return
              addMember.mutate(username, {
                onSuccess: () => {
                  setNewUsername('')
                  toast('已加入组织')
                },
                onError: (error) => toast(errorMessage(error), 'danger'),
              })
            }}
          >
            <input
              value={newUsername}
              onChange={(event) => setNewUsername(event.target.value)}
              placeholder="输入已有用户名，拉入本组织"
              className={inputClass}
            />
            <button type="submit" disabled={addMember.isPending} className={secondaryButtonClass}>
              添加成员
            </button>
          </form>
        )}

        {isAdmin && (
          <form
            className="border-line mt-6 flex gap-2 border-t pt-4"
            onSubmit={(event) => {
              event.preventDefault()
              const name = newName.trim()
              if (!name) return
              createOrg.mutate(name, {
                onSuccess: () => {
                  setNewName('')
                  toast(`已创建组织「${name}」，你已成为其管理员`)
                },
                onError: (error) => toast(errorMessage(error), 'danger'),
              })
            }}
          >
            <input
              value={newName}
              onChange={(event) => setNewName(event.target.value)}
              placeholder="新组织名称（创建后你将迁入并成为管理员）"
              className={inputClass}
            />
            <button type="submit" disabled={createOrg.isPending} className={secondaryButtonClass}>
              创建组织
            </button>
          </form>
        )}
      </>
    )
  }

  return (
    <Section title="组织与成员" hint="同一组织共享风格与模型设置。">
      {body}
    </Section>
  )
}

function MemberRow({
  member,
  isAdmin,
  onToggleRole,
  onRemove,
}: {
  member: Member
  isAdmin: boolean
  onToggleRole: () => void
  onRemove: () => void
}) {
  return (
    <li className="flex items-center gap-3 py-2.5">
      <span className="bg-brand-soft text-brand-strong grid size-7 shrink-0 place-items-center rounded-full text-xs font-semibold">
        {member.username.slice(0, 1).toUpperCase()}
      </span>
      <span className="text-ink flex-1 truncate text-sm">{member.username}</span>
      <RoleBadge role={member.role} />
      {isAdmin && (
        <span className="flex gap-1">
          <button type="button" onClick={onToggleRole} className={linkButtonClass}>
            {member.role === 'admin' ? '降为成员' : '设为管理员'}
          </button>
          <button
            type="button"
            onClick={onRemove}
            className="text-danger rounded-chip px-2 py-1 text-xs transition-colors hover:bg-soft"
          >
            移除
          </button>
        </span>
      )}
    </li>
  )
}

function StyleSection({ isAdmin }: { isAdmin: boolean }) {
  const { styles, isLoading } = useStyles()
  const { create, update, remove } = useStyleMutations()
  const [editing, setEditing] = useState<Style | null>(null)
  const [name, setName] = useState('')
  const [prompt, setPrompt] = useState('')

  const startEdit = (style: Style) => {
    setEditing(style)
    setName(style.name)
    setPrompt(style.prompt)
  }
  const reset = () => {
    setEditing(null)
    setName('')
    setPrompt('')
  }
  const submit = () => {
    const body = { name: name.trim(), prompt: prompt.trim() }
    if (!body.name || !body.prompt) return
    if (editing) {
      update.mutate(
        { id: editing.id, body },
        { onSuccess: () => toast('已保存风格'), onError: (error) => toast(errorMessage(error), 'danger') },
      )
    } else {
      create.mutate(body, {
        onSuccess: () => toast('已新增风格'),
        onError: (error) => toast(errorMessage(error), 'danger'),
      })
    }
    reset()
  }

  return (
    <Section title="风格预设" hint="文生图时可选用的一段提示词预设，组织内共享，管理员维护。">
      {isLoading ? (
        <p className="text-faint text-sm">加载中…</p>
      ) : styles.length === 0 ? (
        <p className="text-faint text-sm">还没有风格预设。</p>
      ) : (
        <ul className="divide-line divide-y">
          {styles.map((style) => (
            <li key={style.id} className="flex items-start gap-3 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="text-ink text-sm font-medium">{style.name}</p>
                <p className="text-faint mt-0.5 line-clamp-2 text-xs break-all">{style.prompt}</p>
              </div>
              {isAdmin && (
                <span className="flex shrink-0 gap-1">
                  <button type="button" onClick={() => startEdit(style)} className={linkButtonClass}>
                    编辑
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      remove.mutate(style.id, {
                        onSuccess: () => toast('已删除风格'),
                        onError: (error) => toast(errorMessage(error), 'danger'),
                      })
                    }
                    className="text-danger rounded-chip px-2 py-1 text-xs transition-colors hover:bg-soft"
                  >
                    删除
                  </button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}

      {isAdmin && (
        <form
          className="border-line mt-4 space-y-2 border-t pt-4"
          onSubmit={(event) => {
            event.preventDefault()
            submit()
          }}
        >
          <div className="flex items-center gap-2">
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder={editing ? `编辑「${editing.name}」` : '风格名称，例如：日系清新'}
              className={inputClass}
            />
            <button
              type="submit"
              disabled={create.isPending || update.isPending}
              className={secondaryButtonClass}
            >
              {editing ? '保存修改' : '新增风格'}
            </button>
            {editing && (
              <button type="button" onClick={reset} className={linkButtonClass}>
                取消
              </button>
            )}
          </div>
          <textarea
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            rows={2}
            placeholder="风格提示词，生成时会拼接在用户描述之后。例如：柔和的晨光，低饱和度配色，胶片质感"
            className={`${inputClass} resize-none`}
          />
        </form>
      )}
    </Section>
  )
}

function ModelSection() {
  const { settings, isLoading } = useOrgSettings()
  const update = useUpdateSettings()
  // 本地编辑态：null 表示还没动过，直接用服务端值
  const [provider, setProvider] = useState<string | null>(null)
  const [baseUrl, setBaseUrl] = useState<string | null>(null)
  const [apiKey, setApiKey] = useState<string | null>(null)
  const [models, setModels] = useState<string[] | null>(null)
  const [defaultModel, setDefaultModel] = useState<string | null>(null)
  const [plannerModel, setPlannerModel] = useState<string | null>(null)
  const [modelInput, setModelInput] = useState('')
  // 从远端拉到的模型列表；null 表示还没拉过/已收起
  const [remoteModels, setRemoteModels] = useState<string[] | null>(null)
  const remote = useRemoteModels()

  if (isLoading || !settings) {
    return (
      <Section title="模型设置" hint="仅管理员可读写。">
        <p className="text-faint text-sm">{isLoading ? '加载中…' : '暂时无法读取组织设置'}</p>
      </Section>
    )
  }

  const currentModels = models ?? settings.image_models

  const save = () => {
    update.mutate(
      {
        image_provider: provider ?? settings.image_provider,
        image_api_base_url: baseUrl ?? settings.image_api_base_url,
        image_api_key: apiKey ?? settings.image_api_key,
        image_models: currentModels,
        default_image_model: defaultModel ?? settings.default_image_model,
        planner_model: plannerModel ?? settings.planner_model,
      },
      {
        onSuccess: () => toast('模型设置已保存'),
        onError: (error) => toast(errorMessage(error), 'danger'),
      },
    )
  }

  const addModel = () => {
    const id = modelInput.trim()
    if (!id || currentModels.includes(id)) return
    setModels([...currentModels, id])
    setModelInput('')
  }
  const removeModel = (id: string) => {
    setModels(currentModels.filter((item) => item !== id))
    if ((defaultModel ?? settings.default_image_model) === id) setDefaultModel('')
  }

  const fetchRemote = () => {
    remote.mutate(
      {
        base_url: (baseUrl ?? settings.image_api_base_url).trim(),
        api_key: (apiKey ?? settings.image_api_key).trim(),
      },
      {
        onSuccess: (data) => {
          setRemoteModels(data.models)
          if (data.models.length === 0) toast('模型服务未返回任何模型', 'danger')
        },
        onError: (error) => toast(errorMessage(error), 'danger'),
      },
    )
  }

  return (
    <Section title="模型设置" hint="组织内共享；API Key 明文保存，仅管理员可见。">
      <div className="space-y-4">
        <Field label="图像服务协议" hint="决定调用方式：DashScope 原生或 OpenAI 兼容（DMXAPI、one-api 等）">
          <select
            value={provider ?? settings.image_provider}
            onChange={(event) => setProvider(event.target.value)}
            className={inputClass}
          >
            <option value="">跟随系统设置（.env 的 IMAGE_PROVIDER）</option>
            <option value="dashscope">DashScope（阿里百炼）</option>
            <option value="openai">OpenAI 兼容（/v1/images）</option>
          </select>
        </Field>

        <Field label="图像服务 Base URL" hint="留空使用系统默认（DashScope）">
          <input
            value={baseUrl ?? settings.image_api_base_url}
            onChange={(event) => setBaseUrl(event.target.value)}
            placeholder="https://dashscope.aliyuncs.com"
            className={`${inputClass} font-mono`}
          />
        </Field>

        <Field label="API Key" hint="明文显示，用于组织内所有生图与编排调用">
          <input
            type="text"
            value={apiKey ?? settings.image_api_key}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder="sk-..."
            autoComplete="off"
            className={`${inputClass} font-mono`}
          />
        </Field>

        <Field label="可选生图模型" hint="创作页成员只能从这个列表里选；列表第一个会作为默认值。">
          <div className="flex flex-wrap items-center gap-1.5">
            {currentModels.length === 0 && <span className="text-faint text-sm">还没有配置模型</span>}
            {currentModels.map((id) => (
              <span
                key={id}
                className="border-line bg-soft text-ink flex items-center gap-1 rounded-chip border px-2 py-1 font-mono text-xs"
              >
                {id}
                <button
                  type="button"
                  aria-label={`移除 ${id}`}
                  onClick={() => removeModel(id)}
                  className="text-faint hover:text-danger"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
          <div className="mt-2 flex gap-2">
            <input
              value={modelInput}
              onChange={(event) => setModelInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault()
                  addModel()
                }
              }}
              placeholder="模型 ID，例如 qwen-image-3.0-pro"
              className={`${inputClass} font-mono`}
            />
            <button type="button" onClick={addModel} className={secondaryButtonClass}>
              添加
            </button>
            <button
              type="button"
              onClick={fetchRemote}
              disabled={remote.isPending}
              className={secondaryButtonClass}
            >
              {remote.isPending ? '获取中…' : '获取模型'}
            </button>
          </div>

          {remoteModels !== null && (
            <div className="border-line bg-paper mt-2 rounded-control border p-3">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-faint text-xs">
                  服务端可用模型，点 + 加入可选列表（文本模型也可用作编排模型参考）
                </span>
                <button
                  type="button"
                  onClick={() => setRemoteModels(null)}
                  className={linkButtonClass}
                >
                  收起
                </button>
              </div>
              {remoteModels.length === 0 ? (
                <p className="text-faint text-sm">模型服务未返回任何模型。</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {remoteModels.map((id) => {
                    const added = currentModels.includes(id)
                    return (
                      <button
                        key={id}
                        type="button"
                        disabled={added}
                        onClick={() => {
                          setModels([...currentModels, id])
                          toast(`已添加 ${id}，记得保存设置`)
                        }}
                        title={added ? '已在可选列表' : `添加 ${id}`}
                        className={`rounded-chip border px-2 py-1 font-mono text-xs transition-colors ${
                          added
                            ? 'border-brand text-brand-strong bg-brand-soft cursor-default'
                            : 'border-line text-ink hover:bg-soft'
                        }`}
                      >
                        {added ? `${id} ✓` : `+ ${id}`}
                      </button>
                    )
                  })}
                </div>
              )}
            </div>
          )}
        </Field>

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="默认生图模型" hint="成员不选时使用">
            <select
              value={defaultModel ?? settings.default_image_model}
              onChange={(event) => setDefaultModel(event.target.value)}
              className={inputClass}
            >
              <option value="">跟随列表第一个</option>
              {currentModels.map((id) => (
                <option key={id} value={id}>
                  {id}
                </option>
              ))}
            </select>
          </Field>

          <Field label="编排模型" hint="编辑页对话规划的文本模型，组织内统一">
            <input
              value={plannerModel ?? settings.planner_model}
              onChange={(event) => setPlannerModel(event.target.value)}
              placeholder="例如 qwen-plus"
              className={`${inputClass} font-mono`}
            />
          </Field>
        </div>

        <div className="border-line flex items-center gap-3 border-t pt-4">
          <button
            type="button"
            onClick={save}
            disabled={update.isPending}
            className="bg-ink hover:bg-dark rounded-control px-4 py-2 text-sm font-medium text-white transition-colors disabled:cursor-not-allowed disabled:opacity-40"
          >
            {update.isPending ? '保存中…' : '保存设置'}
          </button>
          {update.isError && (
            <span className="text-danger text-xs">{errorMessage(update.error)}</span>
          )}
        </div>
      </div>
    </Section>
  )
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="text-ink block text-sm font-medium">{label}</span>
      {hint && <span className="text-faint mt-0.5 block text-xs">{hint}</span>}
      <div className="mt-1.5">{children}</div>
    </label>
  )
}
