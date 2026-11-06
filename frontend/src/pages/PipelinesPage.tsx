import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { ApiError } from '@/api/client'
import type { PipelineItem, PipelineSummary } from '@/api/pipelines'
import { isTerminal, type RunStatus } from '@/api/runs'
import PipelineForm from '@/components/PipelineForm'
import ProgressBar from '@/components/ui/ProgressBar'
import { errorMessage } from '@/hooks/useAuth'
import { useCancelPipeline, useCreatePipeline, usePipeline, usePipelines } from '@/hooks/usePipelines'
import { formatDateTime } from '@/lib/format'

const PAGE_SIZE = 48
const STATUS_LABELS: Record<RunStatus, string> = {
  queued: '等待开始', running: '生成中', succeeded: '已完成', failed: '失败', canceled: '已取消',
}
const actionClass = 'border-line text-muted hover:text-ink rounded-control border px-4 py-2 text-sm font-medium disabled:opacity-40'

export default function PipelinesPage() {
  const { runId } = useParams()
  return runId ? <Watch key={runId} id={runId} /> : <Compose />
}

function Compose() {
  const navigate = useNavigate()
  const create = useCreatePipeline()
  const history = usePipelines()

  return (
    <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-10">
      <h1 className="text-ink text-2xl font-semibold tracking-tight">流水线</h1>
      <p className="text-muted mt-2 mb-8 text-sm leading-relaxed">一套提示词或参考图，持续生成一组独立图片。交给后台，随时回来查看结果。</p>
      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <div>
          <PipelineForm pending={create.isPending} onSubmit={(input) => create.mutate(input, {
            onSuccess: (pipeline) => navigate(`/pipelines/${pipeline.run.id}`),
          })} />
          {create.isError && <p role="alert" className="text-danger mt-3 text-sm">{errorMessage(create.error)}</p>}
        </div>
        <section aria-label="流水线任务列表">
          <h2 className="text-ink mb-4 text-base font-semibold">最近任务</h2>
          {history.isPending ? <p className="text-faint text-sm">加载中…</p>
            : history.isError ? (
              <div className="text-danger text-sm" role="alert">
                <p>{errorMessage(history.error)}</p>
                <button type="button" onClick={() => void history.refetch()} className="mt-3 underline">重新加载</button>
              </div>
            ) : history.data.length === 0 ? (
              <div className="border-line rounded-card border border-dashed px-6 py-12 text-center">
                <p className="text-muted text-sm">还没有流水线任务</p>
                <p className="text-faint mt-2 text-xs">创建后可在这里查看进度和下载图片。</p>
              </div>
            ) : (
              <ul className="space-y-3">
                {history.data.map((item) => <HistoryItem key={item.run.id} item={item} />)}
              </ul>
            )}
        </section>
      </div>
    </div>
  )
}

function HistoryItem({ item }: { item: PipelineSummary }) {
  return (
    <li>
      <Link to={`/pipelines/${item.run.id}`} className="border-line bg-paper hover:border-brand rounded-card block border p-5 transition-colors">
        <div className="flex items-start justify-between gap-3">
          <h3 className="text-ink min-w-0 truncate text-sm font-medium">{item.name}</h3>
          <Status status={item.run.status} />
        </div>
        <p className="text-muted mt-3 text-xs tabular-nums">目标 {item.total} 张 · 成功 {item.succeeded} · 失败 {item.failed}{item.canceled > 0 ? ` · 取消 ${item.canceled}` : ''}</p>
        <ProgressBar value={item.run.progress} className="mt-3 h-1 rounded-full" />
        <div className="text-faint mt-3 flex flex-wrap justify-between gap-2 text-xs">
          <span>{item.run.stage}</span><time>{formatDateTime(item.created_at)}</time>
        </div>
      </Link>
    </li>
  )
}

function Watch({ id }: { id: string }) {
  const [page, setPage] = useState(0)
  const query = usePipeline(id, page * PAGE_SIZE)
  const cancel = useCancelPipeline(id)
  const data = query.data

  if (!data) {
    return (
      <div className="mx-auto max-w-5xl px-8 py-12">
        <h1 className="text-ink text-xl font-semibold">
          {query.isPending ? '加载流水线…' : query.error instanceof ApiError && query.error.status === 404 ? '任务不存在或无权访问' : '读取任务失败'}
        </h1>
        {query.isError && <p role="alert" className="text-danger mt-3 text-sm">{errorMessage(query.error)}</p>}
        <Link to="/pipelines" className="text-brand-strong mt-5 inline-block text-sm">返回流水线</Link>
      </div>
    )
  }

  const done = isTerminal(data.run.status)
  const pages = Math.ceil(data.total / PAGE_SIZE)
  const finished = data.succeeded + data.failed + data.canceled

  return (
    <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-10">
      <Link to="/pipelines" className="text-muted hover:text-ink text-xs">返回流水线</Link>
      <header className="mt-4 flex flex-wrap items-start justify-between gap-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-ink break-all text-2xl font-semibold tracking-tight">{data.name}</h1>
            <Status status={data.run.status} />
          </div>
          <p className="text-faint mt-2 text-xs">创建于 {formatDateTime(data.created_at)}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {!done && <button type="button" onClick={() => cancel.mutate()} disabled={cancel.isPending} className={actionClass}>{cancel.isPending ? '取消中…' : '取消任务'}</button>}
          {data.succeeded > 0 && (
            <a href={`/api/pipelines/${id}/export`} download className="bg-ink hover:bg-dark rounded-control px-4 py-2 text-sm font-medium text-white">打包下载 · {data.succeeded} 张</a>
          )}
          <Link to="/pipelines" className={actionClass}>新建任务</Link>
        </div>
      </header>

      <section className="border-line bg-paper rounded-card mt-7 border p-5 sm:p-6" aria-label="流水线进度">
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <p className="text-ink font-medium">{data.run.stage}</p>
          <p className="text-muted tabular-nums">{finished} / {data.total} 张已处理 · {data.run.progress}%</p>
        </div>
        <ProgressBar value={data.run.progress} className="mt-4 h-1.5 rounded-full" />
        <p className="text-muted mt-4 text-sm tabular-nums" aria-live="polite">
          成功 {data.succeeded} · 失败 {data.failed} · 生成中 {data.running} · 等待 {data.queued} · 已取消 {data.canceled}
        </p>
        {data.running > 0 || !done ? <p className="text-faint mt-3 text-xs">可以关闭页面，后台会继续。取消仅停止后续图片，已发出的请求可能仍产生费用和结果。</p> : null}
        {data.failed > 0 && <p className="text-danger mt-3 text-xs">失败项未自动重试，可在下方查看原因。已成功图片不受影响。</p>}
        {data.run.error && <p role="alert" className="text-danger mt-2 text-sm">{data.run.error}</p>}
        {cancel.isError && <p role="alert" className="text-danger mt-2 text-sm">{errorMessage(cancel.error)}</p>}
        {query.isError && <p role="alert" className="text-danger mt-2 text-sm">进度刷新失败：{errorMessage(query.error)}</p>}
      </section>

      <details className="border-line bg-paper rounded-card mt-4 border px-5 py-4">
        <summary className="text-muted cursor-pointer text-sm">查看任务配置 · {data.input.ratio} · {data.input.model || '组织默认模型'}</summary>
        <p className="text-ink mt-4 whitespace-pre-wrap break-words text-sm leading-relaxed">{data.input.prompt}</p>
        {data.input.negative_prompt && <p className="text-muted mt-3 break-words text-xs">排除项：{data.input.negative_prompt}</p>}
        {data.references.length > 0 && (
          <div className="mt-4 flex gap-3">{data.references.map((asset, index) => (
            <a key={asset.id} href={asset.url} target="_blank" rel="noreferrer"><img src={asset.url} alt={`参考图 ${index + 1}`} className="border-line size-20 rounded-control border object-cover" /></a>
          ))}</div>
        )}
      </details>

      <section className="mt-8" aria-label="逐张生成结果">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-ink text-base font-semibold">生成结果</h2>
          <span className="text-faint text-xs">第 {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, data.total)} 张，共 {data.total} 张</span>
        </div>
        <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4">
          {data.items.map((item) => <ResultItem key={item.run_id} item={item} />)}
        </ul>
        {pages > 1 && (
          <nav aria-label="结果分页" className="mt-7 flex items-center justify-center gap-4">
            <button type="button" disabled={page === 0 || query.isFetching} onClick={() => setPage((current) => current - 1)} className={actionClass}>上一页</button>
            <span className="text-muted text-sm tabular-nums">{page + 1} / {pages}</span>
            <button type="button" disabled={page + 1 >= pages || query.isFetching} onClick={() => setPage((current) => current + 1)} className={actionClass}>下一页</button>
          </nav>
        )}
      </section>
    </div>
  )
}

function ResultItem({ item }: { item: PipelineItem }) {
  return (
    <li className="border-line bg-paper rounded-card overflow-hidden border">
      {item.output ? (
        <a href={item.output.url} target="_blank" rel="noreferrer" aria-label={`查看第 ${item.index} 张原图`}>
          <img src={item.output.url} alt={`流水线结果 ${item.index}`} loading="lazy" className="bg-soft aspect-square w-full object-contain" />
        </a>
      ) : (
        <div className="bg-soft flex aspect-square flex-col items-center justify-center gap-2 px-4 text-center">
          <span className={`text-sm ${item.status === 'failed' ? 'text-danger' : 'text-faint'}`}>{STATUS_LABELS[item.status]}</span>
          {item.status === 'running' && <span className="text-faint text-xs">正在请求模型</span>}
        </div>
      )}
      <div className="p-3">
        <div className="flex items-center justify-between gap-2"><span className="text-muted text-xs tabular-nums">#{String(item.index).padStart(3, '0')}</span><Status status={item.status} /></div>
        {item.error && <p className="text-danger mt-2 break-words text-xs leading-relaxed">{item.error}</p>}
      </div>
    </li>
  )
}

function Status({ status }: { status: RunStatus }) {
  const color = status === 'failed' ? 'text-danger bg-danger/10'
    : status === 'succeeded' ? 'text-success bg-success/10'
      : status === 'running' ? 'text-brand-strong bg-brand-soft' : 'text-muted bg-soft'
  return <span className={`shrink-0 rounded-chip px-2 py-1 text-[11px] font-medium ${color}`}>{STATUS_LABELS[status]}</span>
}
