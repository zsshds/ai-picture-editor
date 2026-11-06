import { useRef, useState } from 'react'

import { ACCEPTED_TYPES, type Asset } from '@/api/assets'
import type { Style } from '@/api/styles'
import { RATIO_LABELS, type GenerateInput, type Ratio } from '@/api/runs'
import { checkFile, useUploadAsset } from '@/hooks/useAssets'
import { errorMessage } from '@/hooks/useAuth'

const RATIOS = Object.keys(RATIO_LABELS) as Ratio[]
const COUNTS = [1, 2, 4, 6]
const MAX_REFERENCES = 3

export default function GenerateForm({
  onSubmit,
  pending,
  defaultPrompt = '',
  styles = [],
  models = [],
  defaultModel = '',
}: {
  onSubmit: (input: GenerateInput) => void
  pending: boolean
  defaultPrompt?: string
  /** 组织共享的风格预设，管理员维护 */
  styles?: Style[]
  /** 组织可用的生图模型，管理员配置 */
  models?: string[]
  defaultModel?: string
}) {
  const [prompt, setPrompt] = useState(defaultPrompt)
  const [ratio, setRatio] = useState<Ratio>('1:1')
  const [count, setCount] = useState(4)
  const [negative, setNegative] = useState('')
  const [advanced, setAdvanced] = useState(false)
  const [styleId, setStyleId] = useState('')
  const [model, setModel] = useState(defaultModel)
  const [references, setReferences] = useState<Asset[]>([])
  const [uploading, setUploading] = useState(false)
  const [referenceError, setReferenceError] = useState<string | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const uploadLock = useRef(false)
  const upload = useUploadAsset()

  const canSubmit = prompt.trim().length > 0 && !pending && !uploading

  const addReferences = async (files: File[]) => {
    if (!files.length || pending || uploadLock.current) return
    if (references.length + files.length > MAX_REFERENCES) {
      setReferenceError(`最多添加 ${MAX_REFERENCES} 张参考图`)
      return
    }
    for (const file of files) {
      const problem = checkFile(file)
      if (problem) {
        setReferenceError(`${file.name}：${problem}`)
        return
      }
    }

    uploadLock.current = true
    setUploading(true)
    setReferenceError(null)
    try {
      for (const file of files) {
        const asset = await upload.mutateAsync(file)
        setReferences((current) => [...current, asset])
      }
    } catch (error) {
      setReferenceError(errorMessage(error))
    } finally {
      uploadLock.current = false
      setUploading(false)
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        if (!canSubmit) return
        onSubmit({
          prompt: prompt.trim(),
          ratio,
          count,
          negative_prompt: negative.trim() || undefined,
          model: model || undefined,
          style_id: styleId || undefined,
          reference_asset_ids: references.length ? references.map((asset) => asset.id) : undefined,
        })
      }}
      className="border-line bg-paper shadow-panel rounded-panel border p-2"
    >
      <textarea
        rows={3}
        value={prompt}
        onChange={(event) => setPrompt(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault()
            event.currentTarget.form?.requestSubmit()
          }
        }}
        placeholder={references.length
          ? '描述如何调整参考图，例如：保留主体和构图，细化边缘与纹理，提升清晰度'
          : '描述你想要的画面，例如：白色陶瓷马克杯放在浅木色桌面，晨光从左侧照入。回车生成，Shift+Enter 换行'}
        aria-label="画面描述"
        className="text-ink placeholder:text-faint w-full resize-none bg-transparent px-4 pt-3 pb-1 text-[15px] leading-relaxed outline-none"
      />

      <div className="px-4 pt-1 pb-3">
        <div className="flex flex-wrap items-center gap-2">
          {references.map((asset, index) => (
            <div key={asset.id} className="border-line relative rounded-lg border">
              <img
                src={asset.url}
                alt={`参考图 ${index + 1}`}
                className="size-16 rounded-lg object-cover"
              />
              <button
                type="button"
                aria-label={`移除参考图 ${index + 1}`}
                disabled={pending || uploading}
                onClick={() => {
                  setReferences((current) => current.filter((item) => item.id !== asset.id))
                  setReferenceError(null)
                }}
                className="bg-ink absolute -top-1.5 -right-1.5 grid size-5 place-items-center rounded-full text-xs text-white disabled:opacity-40"
              >
                ×
              </button>
            </div>
          ))}
          <button
            type="button"
            disabled={pending || uploading || references.length >= MAX_REFERENCES}
            onClick={() => fileInput.current?.click()}
            className="border-line text-muted hover:text-ink rounded-control border px-3 py-2 text-xs transition-colors disabled:cursor-not-allowed disabled:opacity-40"
          >
            {uploading ? '上传参考图中…' : '添加参考图'}
          </button>
          <span className="text-faint text-[11px]">
            {references.length
              ? `图生图 · ${references.length} / ${MAX_REFERENCES} 张参考图`
              : '可选，添加后使用图生图 · 最多 3 张 · JPG / PNG / WebP · 单张不超过 20 MB'}
          </span>
        </div>
        <input
          ref={fileInput}
          type="file"
          aria-label="参考图文件"
          accept={ACCEPTED_TYPES.join(',')}
          multiple
          hidden
          disabled={pending || uploading || references.length >= MAX_REFERENCES}
          onChange={(event) => {
            const files = Array.from(event.target.files ?? [])
            event.target.value = ''
            void addReferences(files)
          }}
        />
        {referenceError && <p role="alert" className="text-danger mt-2 text-xs">{referenceError}</p>}
      </div>

      <div className="flex flex-wrap items-center gap-2 px-2 pb-1">
        <Segmented
          label="比例"
          options={RATIOS.map((value) => ({ value, label: value }))}
          value={ratio}
          onChange={setRatio}
        />
        <Segmented
          label="数量"
          options={COUNTS.map((value) => ({ value, label: String(value) }))}
          value={count}
          onChange={setCount}
        />

        <button
          type="button"
          onClick={() => setAdvanced((open) => !open)}
          className="text-muted hover:text-ink rounded-control px-2 py-1.5 text-xs font-medium transition-colors"
        >
          {advanced ? '收起排除项' : '排除项'}
        </button>

        <div className="ml-auto flex items-center gap-2">
          {styles.length > 0 && (
            <Select
              label="风格"
              value={styleId}
              onChange={setStyleId}
              options={[
                { value: '', label: '默认风格' },
                ...styles.map((style) => ({ value: style.id, label: style.name })),
              ]}
            />
          )}
          {models.length > 0 && (
            <Select
              label="模型"
              value={model}
              onChange={setModel}
              options={models.map((item) => ({
                value: item,
                label: item === defaultModel ? `${item}（默认）` : item,
              }))}
            />
          )}

          <button
            type="submit"
            disabled={!canSubmit}
            className="bg-ink hover:bg-dark rounded-control px-4 py-2 text-sm font-medium text-white transition-all duration-150 active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-40 disabled:active:scale-100"
          >
            {pending ? '提交中…' : '生成'}
          </button>
        </div>
      </div>
      <p className="text-faint px-3 pb-2 text-[11px]">
        {pending ? '任务已提交，稍后会跳到候选页' : '回车生成 · Shift+Enter 换行'}
      </p>

      {advanced && (
        <div className="border-line animate-fade-in mt-1 border-t px-4 py-3">
          <input
            value={negative}
            onChange={(event) => setNegative(event.target.value)}
            placeholder="不希望出现的内容，例如：文字、水印、多余的手"
            aria-label="排除项"
            className="text-ink placeholder:text-faint w-full bg-transparent text-sm outline-none"
          />
        </div>
      )}
    </form>
  )
}

function Select({
  label,
  value,
  onChange,
  options,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  options: { value: string; label: string }[]
}) {
  return (
    <label className="border-line rounded-control flex items-center gap-1 border px-2 py-1.5">
      <span className="text-faint text-xs">{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-label={label}
        className="text-ink max-w-44 cursor-pointer truncate bg-transparent text-xs font-medium outline-none"
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )
}

function Segmented<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string
  options: { value: T; label: string }[]
  value: T
  onChange: (value: T) => void
}) {
  return (
    <div className="border-line rounded-control flex items-center gap-0.5 border p-0.5">
      <span className="text-faint px-1.5 text-xs">{label}</span>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          onClick={() => onChange(option.value)}
          aria-pressed={option.value === value}
          className={`rounded-[6px] px-2 py-1 text-xs font-medium transition-all duration-150 active:scale-95 ${
            option.value === value ? 'bg-ink text-white' : 'text-muted hover:bg-soft hover:text-ink'
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}
