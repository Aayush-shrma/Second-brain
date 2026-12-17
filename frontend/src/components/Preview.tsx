import { ExternalLink, FolderOpen, Loader2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, fmtAgo, fmtSize, shortPath } from '../api'
import type { FileDetail, Similar } from '../api'
import { KindIcon } from './KindIcon'

interface Props {
  fileId: number
  highlight?: string
  onClose: () => void
  onPick: (id: number) => void
}

export function Preview({ fileId, highlight, onClose, onPick }: Props) {
  const [file, setFile] = useState<FileDetail | null>(null)
  const [similar, setSimilar] = useState<Similar[]>([])
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    setFile(null)
    setErr(null)
    setSimilar([])
    api.file(fileId).then((f) => live && setFile(f)).catch((e) => live && setErr(e.message))
    api.similar(fileId).then((s) => live && setSimilar(s)).catch(() => {})
    return () => {
      live = false
    }
  }, [fileId])

  async function open(reveal: boolean) {
    try {
      await api.open(fileId, reveal)
    } catch (e) {
      setErr((e as Error).message)
    }
  }

  return (
    <aside className="fixed inset-y-0 right-0 z-20 flex w-[min(440px,90vw)] shrink-0 flex-col border-l border-ink-800 bg-ink-900 shadow-2xl xl:static xl:shadow-none">
      <div className="flex items-start gap-3 border-b border-ink-800 px-5 py-4">
        {file && <KindIcon kind={file.kind} />}
        <div className="min-w-0 flex-1">
          <div className="truncate font-medium" title={file?.name}>
            {file?.name ?? 'Loading…'}
          </div>
          {file && (
            <div className="truncate text-xs text-ink-400" title={file.path}>
              {shortPath(file.path)} · {fmtSize(file.size)} · edited {fmtAgo(file.mtime)}
            </div>
          )}
        </div>
        <button onClick={onClose} className="rounded p-1 text-ink-400 hover:bg-ink-800 hover:text-ink-100" title="Close (Esc)">
          <X size={16} />
        </button>
      </div>

      {file && (
        <div className="flex gap-2 px-5 pt-3">
          <button
            onClick={() => open(false)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3 py-1.5 text-sm font-medium text-ink-950 hover:bg-brand/90"
          >
            <ExternalLink size={14} /> Open
          </button>
          <button
            onClick={() => open(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-ink-700 px-3 py-1.5 text-sm text-ink-300 hover:border-ink-600 hover:text-ink-100"
          >
            <FolderOpen size={14} /> Show in folder
          </button>
        </div>
      )}

      <div className="scroll-thin flex-1 overflow-y-auto px-5 py-4">
        {err && <p className="text-sm text-rose-300">{err}</p>}
        {!file && !err && <Loader2 size={16} className="animate-spin text-ink-400" />}
        {file?.kind === 'image' && (
          <img src={api.rawUrl(file.file_id)} alt={file.name} className="mb-4 w-full rounded-lg border border-ink-800" />
        )}
        {file?.kind === 'image' && similar.length > 0 && (
          <div className="mb-4">
            <h4 className="mb-2 text-[11px] font-medium tracking-wider text-ink-400 uppercase">Looks similar</h4>
            <div className="grid grid-cols-4 gap-1.5">
              {similar.map((s) => (
                <button key={s.file_id} onClick={() => onPick(s.file_id)} title={s.name} aria-label={`Open ${s.name}`}>
                  <img
                    src={api.thumbUrl(s.file_id)}
                    alt=""
                    loading="lazy"
                    className="aspect-square w-full rounded-md border border-ink-800 object-cover hover:border-brand/50"
                  />
                </button>
              ))}
            </div>
          </div>
        )}
        {file?.error && <p className="mb-3 rounded-lg bg-amber-400/10 px-3 py-2 text-sm text-amber-200">Could not read this file: {file.error}</p>}
        {file && (
          <>
            {file.kind === 'image' && file.text && (
              <h4 className="mb-2 text-[11px] font-medium tracking-wider text-ink-400 uppercase">Text found in image</h4>
            )}
            <Text text={file.text} highlight={highlight} mono={file.kind === 'code' || file.kind === 'data'} />
            {!file.text && !file.error && <p className="text-sm text-ink-400">No readable text in this file.</p>}
          </>
        )}
      </div>

      {similar.length > 0 && file?.kind !== 'image' && (
        <div className="border-t border-ink-800 px-5 py-3">
          <h4 className="mb-2 text-[11px] font-medium tracking-wider text-ink-400 uppercase">Related files</h4>
          <ul className="space-y-0.5">
            {similar.map((s) => (
              <li key={s.file_id}>
                <button
                  onClick={() => onPick(s.file_id)}
                  className="flex w-full items-center gap-2.5 rounded-lg px-1.5 py-1.5 text-left hover:bg-ink-800"
                >
                  <KindIcon kind={s.kind} size="sm" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm">{s.name}</span>
                    <span className="block truncate text-xs text-ink-400">{shortPath(s.path)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </aside>
  )
}

/** Shows the extracted text and scrolls to the first highlighted term. */
function Text({ text, highlight, mono }: { text: string; highlight?: string; mono: boolean }) {
  const terms = (highlight ?? '')
    .toLowerCase()
    .split(/\W+/)
    .filter((t) => t.length > 2)
  const parts = terms.length ? text.split(new RegExp(`(${terms.map(escape).join('|')})`, 'gi')) : [text]
  let first = true
  return (
    <pre
      className={`text-[13px] leading-relaxed break-words whitespace-pre-wrap text-ink-300 ${mono ? 'font-mono' : 'font-sans'}`}
    >
      {parts.map((p, i) => {
        if (i % 2 === 0) return p
        const ref = first ? (el: HTMLElement | null) => el?.scrollIntoView({ block: 'center' }) : undefined
        first = false
        return (
          <mark key={i} ref={ref}>
            {p}
          </mark>
        )
      })}
    </pre>
  )
}

function escape(s: string) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}
