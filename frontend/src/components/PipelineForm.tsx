import { useRef, useState } from 'react'

import { ACCEPTED_TYPES, type Asset } from '@/api/assets'
import type { PipelineInput } from '@/api/pipelines'
import { RATIO_LABELS, type Ratio } from '@/api/runs'
import { checkFile, useAssetLibrary, useUploadAsset } from '@/hooks/useAssets'
import { errorMessage } from '@/hooks/useAuth'
import { useOrgModels } from '@/hooks/useSettings'
import { useStyles } from '@/hooks/useStyles'

const MAX_REFERENCES = 3
const fieldClass = 'border-line bg-paper text-ink rounded-control w-full border px-3 py-2.5 text-sm outline-none focus:border-brand'

export default function PipelineForm({
  pending,
  onSubmit,
}: {
  pending: boolean
  onSubmit: (input: PipelineInput) => void
}) {
  const [name, setName] = useState('生图流水线')
  const [prompt, setPrompt] = useState('')
  const [count, setCount] = useState('20')
  const [ratio, setRatio] = useState<Ratio>('1:1')
  const [model, setModel] = useState('')
  const [styleId, setStyleId] = useState('')
  const [negative, setNegative] = useState('')
  const [references, setReferences] = useState<Asset[]>([])
  const [uploading, setUploading] = useState(false)
  const [referenceError, setReferenceError] = useState<string | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const uploadLock = useRef(false)
  const upload = useUploadAsset()
  const { models, defaultModel, isLoading: modelsLoading } = useOrgModels()
  const { styles } = useStyles()
  const { data: groups = [] } = useAssetLibrary()
  const history = [...new Map(groups.flatMap((group) => group.assets).map((asset) => [asset.id, asset])).values()].slice(0, 12)
  const number = Number(count)
  const validCount = Number.isInteger(number) && number >= 1 && number <= 1000
  const canSubmit = Boolean(name.trim() && (prompt.trim() || references.length))
    && validCount && !pending && !uploading && !modelsLoading

  const add = (asset: Asset) => setReferences((current) =>
    current.length < MAX_REFERENCES && !current.some((item) => item.id === asset.id)
      ? [...current, asset] : current,
  )

  const addFiles = async (files: File[]) => {
    if (!files.length || pending || uploadLock.current) return
    if (references.length + files.length > MAX_REFERENCES) {
      setReferenceError('最多添加 3 张参考图')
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
      for (const file of files) add(await upload.mutateAsync(file))
    } catch (error) {
      setReferenceError(errorMessage(error))
    } finally {
      uploadLock.current = false
      setUploading(false)
    }
  }

  return (
    <form
      className="border-line bg-paper rounded-panel border p-5 sm:p-7"
      onSubmit={(event) => {
        event.preventDefault()
        if (!canSubmit) return
        onSubmit({
          name: name.trim(), prompt: prompt.trim(), count: number, ratio,
          model: model || undefined, style_id: styleId || undefined,
          negative_prompt: negative.trim() || undefined,
          reference_asset_ids: references.map((asset) => asset.id),
        })
      }}
    >
      <fieldset disabled={pending} className="min-w-0 space-y-5">
        <legend className="text-ink mb-5 text-base font-semibold">新建流水线</legend>
        <label className="block">
          <span className="text-muted mb-2 block text-xs font-medium">任务名称</span>
          <input value={name} onChange={(event) => setName(event.target.value)} required maxLength={80} className={fieldClass} />
        </label>
        <label className="block">
          <span className="text-muted mb-2 block text-xs font-medium">提示词</span>
          <textarea
            rows={4} value={prompt} maxLength={1500}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="描述这一组图片的主体、场景与风格。所有图片使用相同提示词，独立生成。"
            className={`${fieldClass} resize-y leading-relaxed`}
          />
        </label>

        <div>
          <div className="mb-2 flex items-center justify-between">
            <span className="text-muted text-xs font-medium">参考图（可选）</span>
            <span className="text-faint text-xs">{references.length} / {MAX_REFERENCES}</span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {references.map((asset, index) => (
              <div key={asset.id} className="relative">
                <img src={asset.url} alt={`参考图 ${index + 1}`} className="border-line size-20 rounded-control border object-cover" />
                <button
                  type="button" aria-label={`移除参考图 ${index + 1}`} disabled={uploading}
                  onClick={() => { setReferences((current) => current.filter((item) => item.id !== asset.id)); setReferenceError(null) }}
                  className="bg-ink absolute -top-1.5 -right-1.5 grid size-6 place-items-center rounded-full text-xs text-white disabled:opacity-40"
                >×</button>
              </div>
            ))}
            <button
              type="button" disabled={uploading || references.length >= MAX_REFERENCES}
              onClick={() => fileInput.current?.click()}
              className="border-line text-muted hover:border-brand hover:text-ink rounded-control border border-dashed px-4 py-5 text-sm disabled:opacity-40"
            >{uploading ? '上传中…' : '+ 上传参考图'}</button>
            <input
              ref={fileInput} type="file" hidden multiple accept={ACCEPTED_TYPES.join(',')}
              aria-label="上传流水线参考图" disabled={uploading || references.length >= MAX_REFERENCES}
              onChange={(event) => {
                const files = Array.from(event.target.files ?? [])
                event.target.value = ''
                void addFiles(files)
              }}
            />
          </div>
          <p className="text-faint mt-2 text-xs">JPG / PNG / WebP，单张不超过 20 MB。仅上传参考图也可创建任务。</p>
          {referenceError && <p role="alert" className="text-danger mt-2 text-xs">{referenceError}</p>}
          {history.length > 0 && (
            <details className="mt-3">
              <summary className="text-muted cursor-pointer text-xs">从历史素材选择</summary>
              <div className="mt-3 flex flex-wrap gap-2">
                {history.map((asset, index) => (
                  <button
                    key={asset.id} type="button" aria-label={`选择历史素材 ${index + 1}`}
                    disabled={uploading || references.length >= MAX_REFERENCES || references.some((item) => item.id === asset.id)}
                    onClick={() => { add(asset); setReferenceError(null) }}
                    className="border-line hover:border-brand rounded-lg border disabled:opacity-30"
                  ><img src={asset.url} alt="" className="size-12 rounded-lg object-cover" loading="lazy" /></button>
                ))}
              </div>
            </details>
          )}
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div>
            <label htmlFor="pipeline-count" className="text-muted mb-2 block text-xs font-medium">生成数量</label>
            <input id="pipeline-count" aria-describedby="pipeline-count-hint" type="number" min={1} max={1000} step={1} required value={count} onChange={(event) => setCount(event.target.value)} className={fieldClass} />
            <p id="pipeline-count-hint" className="text-faint mt-1 text-xs">1–1000 张，逐张生成</p>
          </div>
          <label>
            <span className="text-muted mb-2 block text-xs font-medium">画面比例</span>
            <select value={ratio} onChange={(event) => setRatio(event.target.value as Ratio)} className={fieldClass}>
              {Object.entries(RATIO_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label>
            <span className="text-muted mb-2 block text-xs font-medium">生图模型</span>
            <select value={model} onChange={(event) => setModel(event.target.value)} className={fieldClass} disabled={modelsLoading}>
              <option value="">{modelsLoading ? '加载模型中…' : defaultModel ? `组织默认 · ${defaultModel}` : '使用组织默认模型'}</option>
              {models.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
          <label>
            <span className="text-muted mb-2 block text-xs font-medium">风格预设</span>
            <select value={styleId} onChange={(event) => setStyleId(event.target.value)} className={fieldClass}>
              <option value="">不使用预设</option>
              {styles.map((style) => <option key={style.id} value={style.id}>{style.name}</option>)}
            </select>
          </label>
        </div>
        <label className="block">
          <span className="text-muted mb-2 block text-xs font-medium">排除项（可选）</span>
          <input value={negative} maxLength={1500} onChange={(event) => setNegative(event.target.value)} placeholder="例如：水印、文字、模糊、变形" className={fieldClass} />
        </label>
        <div className="border-line border-t pt-5">
          <p className="text-muted mb-4 text-xs leading-relaxed">任务在后台持续执行，关闭页面不影响生成。单张失败会继续下一张，不自动重试。模型调用可能产生费用。</p>
          <button type="submit" disabled={!canSubmit} className="bg-ink hover:bg-dark rounded-control w-full px-5 py-3 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-40">
            {pending ? '创建中…' : `创建流水线${validCount ? ` · ${number} 张` : ''}`}
          </button>
        </div>
      </fieldset>
    </form>
  )
}
