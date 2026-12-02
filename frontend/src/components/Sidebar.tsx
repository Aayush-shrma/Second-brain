import { AlertTriangle, Brain, Cpu, FolderPlus, KeyRound, Loader2, RefreshCw, Sparkles, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { api, fmtSize } from '../api'
import type { IndexerState, Source, Status } from '../api'

interface Props {
  status: Status | null
  indexer: IndexerState | null
  sources: Source[]
  onChanged: () => void
}

export function Sidebar({ status, indexer, sources, onChanged }: Props) {
  const [path, setPath] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [suggestions, setSuggestions] = useState<string[]>([])

  useEffect(() => {
    api.suggestions().then(setSuggestions).catch(() => {})
  }, [sources.length])

  async function add(p: string) {
    if (!p.trim()) return
    setBusy(true)
    setError(null)
    try {
      await api.addSource(p)
      setPath('')
      onChanged()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const working = indexer && indexer.state !== 'idle'

  return (
    <aside className="flex w-72 shrink-0 flex-col border-r border-ink-800 bg-ink-900">
      <div className="flex items-center gap-2.5 px-5 pt-5 pb-4">
        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand/15 text-brand">
          <Brain size={18} strokeWidth={2} />
        </span>
        <div>
          <div className="text-[15px] font-semibold tracking-tight">Second Brain</div>
          <div className="text-xs text-ink-400">
            {status ? `${status.files.toLocaleString()} files remembered` : 'connecting…'}
          </div>
        </div>
      </div>

      <div className="scroll-thin flex-1 overflow-y-auto px-3">
        <SectionTitle>Folders</SectionTitle>
        {sources.length === 0 && (
          <p className="px-2 pb-2 text-sm text-ink-400">
            Add the folders you want to search. Files never leave this PC.
          </p>
        )}
        <ul className="space-y-0.5">
          {sources.map((s) => (
            <li key={s.id} className="group rounded-lg px-2 py-2 hover:bg-ink-800">
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm" title={s.path}>
                    {s.path.split(/[\\/]/).pop() || s.path}
                  </div>
                  <div className="truncate text-xs text-ink-400" title={s.path}>
                    {s.exists ? `${s.files.toLocaleString()} files · ${fmtSize(s.bytes)}` : 'folder missing'}
                    {s.errors > 0 && <span className="text-amber-300"> · {s.errors} unreadable</span>}
                  </div>
                </div>
                <button
                  title="Rescan"
                  onClick={() => api.rescan(s.id).then(onChanged)}
                  className="rounded p-1 text-ink-400 opacity-0 group-hover:opacity-100 hover:bg-ink-700 hover:text-ink-100"
                >
                  <RefreshCw size={13} />
                </button>
                <button
                  title="Stop searching this folder (your files are not touched)"
                  onClick={() => api.removeSource(s.id).then(onChanged)}
                  className="rounded p-1 text-ink-400 opacity-0 group-hover:opacity-100 hover:bg-ink-700 hover:text-rose-300"
                >
                  <X size={13} />
                </button>
              </div>
            </li>
          ))}
        </ul>

        <form
          className="mt-2 px-1"
          onSubmit={(e) => {
            e.preventDefault()
            add(path)
          }}
        >
          <div className="flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-950 px-2 focus-within:border-brand/60">
            <FolderPlus size={14} className="shrink-0 text-ink-400" />
            <input
              value={path}
              onChange={(e) => setPath(e.target.value)}
              placeholder="Paste a folder path…"
              className="w-full bg-transparent py-2 text-sm outline-none placeholder:text-ink-600"
            />
            {busy && <Loader2 size={14} className="animate-spin text-ink-400" />}
          </div>
          {error && <p className="mt-1.5 px-1 text-xs text-rose-300">{error}</p>}
        </form>

        {suggestions.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5 px-1">
            {suggestions.map((s) => (
              <button
                key={s}
                onClick={() => add(s)}
                className="rounded-full border border-ink-700 px-2.5 py-1 text-xs text-ink-300 hover:border-brand/50 hover:text-ink-100"
              >
                + {label(s, suggestions)}
              </button>
            ))}
          </div>
        )}

        {status && status.files > 0 && (
          <>
            <SectionTitle>What's inside</SectionTitle>
            <dl className="grid grid-cols-2 gap-1.5 px-1 text-sm">
              {Object.entries(status.by_kind).map(([k, n]) => (
                <div key={k} className="rounded-lg bg-ink-850 px-2.5 py-2">
                  <dt className="text-xs text-ink-400 capitalize">{k === 'doc' ? 'docs & notes' : k}</dt>
                  <dd className="font-medium tabular-nums">{n?.toLocaleString()}</dd>
                </div>
              ))}
            </dl>
          </>
        )}
      </div>

      <div className="space-y-2 border-t border-ink-800 px-4 py-3 text-xs">
        <div className="flex items-center gap-2 text-ink-300">
          {working ? (
            <Loader2 size={13} className="shrink-0 animate-spin text-brand" />
          ) : (
            <span className="ml-0.5 h-2 w-2 shrink-0 rounded-full bg-brand" />
          )}
          <span className="truncate" title={indexer?.current ?? ''}>
            {!indexer
              ? 'Connecting…'
              : indexer.state === 'scanning'
                ? 'Looking for files…'
                : indexer.state === 'indexing'
                  ? `Reading ${indexer.current?.split(/[\\/]/).pop()} · ${indexer.queued} left`
                  : 'Up to date · watching for changes'}
          </span>
        </div>
        {status && (
          <>
            <div className="flex items-center gap-2 text-ink-400">
              <Cpu size={13} className="shrink-0" />
              {status.embeddings.error
                ? 'Meaning search off (model failed to load)'
                : status.embeddings.loaded
                  ? 'Meaning search on, running locally'
                  : status.embeddings.enabled
                    ? 'Loading meaning search…'
                    : 'Keyword search only'}
            </div>
            <AiKey llm={status.llm} onChanged={onChanged} />
          </>
        )}
        {indexer?.last_error && (
          <div className="flex items-start gap-2 text-amber-300/90">
            <AlertTriangle size={13} className="mt-px shrink-0" />
            <span className="line-clamp-2">{indexer.last_error}</span>
          </div>
        )}
      </div>
    </aside>
  )
}

const PROVIDER: Record<string, string> = { xai: 'xAI Grok', groq: 'Groq', ollama: 'Ollama' }

/** Shows which AI writes answers, and lets you paste an xAI or Groq key. */
function AiKey({ llm, onChanged }: { llm: Status['llm']; onChanged: () => void }) {
  const [open, setOpen] = useState(false)
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const cloud = llm.name === 'xai' || llm.name === 'groq'

  async function save() {
    setBusy(true)
    setError(null)
    try {
      await api.setKey(key)
      setKey('')
      setOpen(false)
      onChanged()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="text-ink-400">
      <div className="flex items-center gap-2">
        <Sparkles size={13} className={`shrink-0 ${llm.name ? 'text-brand' : ''}`} />
        <span className="min-w-0 flex-1 truncate" title={llm.model ?? ''}>
          {llm.name ? `Answers by ${PROVIDER[llm.name]} · ${llm.model}` : 'Answers off'}
        </span>
        <button onClick={() => setOpen((o) => !o)} className="shrink-0 text-ink-300 underline-offset-2 hover:text-brand hover:underline">
          {cloud ? 'Change' : 'Add key'}
        </button>
      </div>
      {open && (
        <form
          className="mt-2 space-y-1.5"
          onSubmit={(e) => {
            e.preventDefault()
            save()
          }}
        >
          <div className="flex items-center gap-1.5 rounded-lg border border-ink-700 bg-ink-950 px-2 focus-within:border-brand/60">
            <KeyRound size={13} className="shrink-0" />
            <input
              type="password"
              autoFocus
              value={key}
              onChange={(e) => setKey(e.target.value)}
              placeholder="Paste xai-… or gsk_… key"
              className="w-full bg-transparent py-1.5 text-xs text-ink-100 outline-none placeholder:text-ink-600"
            />
            {busy ? (
              <Loader2 size={13} className="shrink-0 animate-spin" />
            ) : (
              <button type="submit" disabled={!key.trim()} className="shrink-0 font-medium text-brand disabled:opacity-40">
                Save
              </button>
            )}
          </div>
          {error && <p className="text-rose-300">{error}</p>}
          <p className="text-ink-600">
            Checked with the provider, then saved only in backend/.env on this PC.
            {cloud && (
              <>
                {' '}
                <button
                  type="button"
                  onClick={() => api.clearKey().then(onChanged)}
                  className="text-ink-400 underline underline-offset-2 hover:text-rose-300"
                >
                  Remove key
                </button>
              </>
            )}
          </p>
        </form>
      )}
    </div>
  )
}

/** Folder name, or "Parent\Name" when two suggestions share a name. */
function label(path: string, all: string[]) {
  const name = (p: string) => p.split(/[\\/]/).pop()
  const parts = path.split(/[\\/]/)
  return all.filter((p) => name(p) === name(path)).length > 1 ? parts.slice(-2).join('\\') : parts.pop()
}

function SectionTitle({ children }: { children: ReactNode }) {
  return <h3 className="px-2 pt-4 pb-2 text-[11px] font-medium tracking-wider text-ink-400 uppercase">{children}</h3>
}
