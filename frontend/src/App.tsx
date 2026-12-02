import { CornerDownLeft, Loader2, Search, Sparkles } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, fmtAgo, shortPath } from './api'
import type { IndexerState, Kind, RecentFile, Result, Source, Status } from './api'
import { AskView } from './components/AskView'
import type { AskState } from './components/AskView'
import { KIND_LABEL, KindIcon } from './components/KindIcon'
import { Preview } from './components/Preview'
import { Sidebar } from './components/Sidebar'

type Mode = 'search' | 'ask'
const KINDS: Kind[] = ['doc', 'pdf', 'image', 'code', 'data']
const PERIODS: { label: string; days: number | null }[] = [
  { label: 'Any time', days: null },
  { label: 'Past week', days: 7 },
  { label: 'Past month', days: 30 },
  { label: 'Past year', days: 365 },
]
const EXAMPLES = [
  'that screenshot with the error message',
  'notes about dynamic programming',
  'how much is my rent deposit?',
  'resume',
]

export default function App() {
  const [status, setStatus] = useState<Status | null>(null)
  const [indexer, setIndexer] = useState<IndexerState | null>(null)
  const [sources, setSources] = useState<Source[]>([])
  const [recent, setRecent] = useState<RecentFile[]>([])

  const [mode, setMode] = useState<Mode>('search')
  const [q, setQ] = useState('')
  const [kinds, setKinds] = useState<Kind[]>([])
  const [days, setDays] = useState<number | null>(null)
  const [results, setResults] = useState<Result[] | null>(null)
  const [searching, setSearching] = useState(false)
  const [cursor, setCursor] = useState(0)
  const [ask, setAsk] = useState<AskState | null>(null)
  const [selected, setSelected] = useState<number | null>(null)

  const input = useRef<HTMLInputElement>(null)
  const askAbort = useRef<AbortController | null>(null)

  const refresh = useCallback(() => {
    api.status().then(setStatus).catch(() => {})
    api.sources().then(setSources).catch(() => {})
    api.recent().then(setRecent).catch(() => {})
  }, [])

  // live indexer progress; refresh counts whenever the indexer goes idle
  useEffect(() => {
    refresh()
    const es = new EventSource('/api/events')
    let prev: string | null = null
    es.onmessage = (e) => {
      const s: IndexerState = JSON.parse(e.data)
      setIndexer(s)
      if (s.state === 'idle' && prev !== 'idle') refresh()
      prev = s.state
    }
    const t = setInterval(refresh, 8000)
    return () => {
      es.close()
      clearInterval(t)
    }
  }, [refresh])

  // search as you type
  useEffect(() => {
    if (mode !== 'search') return
    const query = q.trim()
    if (!query) {
      setResults(null)
      return
    }
    const ctl = new AbortController()
    const t = setTimeout(() => {
      setSearching(true)
      api
        .search(query, kinds, days, ctl.signal)
        .then((r) => {
          setResults(r.results)
          setCursor(0)
        })
        .catch(() => {})
        .finally(() => setSearching(false))
    }, 160)
    return () => {
      clearTimeout(t)
      ctl.abort()
    }
  }, [q, kinds, days, mode, indexer?.state === 'idle'])

  function runAsk() {
    const question = q.trim()
    if (!question) return
    askAbort.current?.abort()
    const ctl = new AbortController()
    askAbort.current = ctl
    const base: AskState = { question, sources: [], answer: '', provider: null, noLlm: false, error: null, done: false }
    setAsk(base)
    api
      .ask(
        question,
        (ev) =>
          setAsk((s) => {
            if (!s || s.question !== question) return s
            switch (ev.type) {
              case 'sources':
                return { ...s, sources: ev.sources }
              case 'provider':
                return { ...s, provider: ev.model }
              case 'token':
                return { ...s, answer: s.answer + ev.text }
              case 'no_llm':
                return { ...s, noLlm: true }
              case 'error':
                return { ...s, error: ev.message }
              case 'done':
                return { ...s, done: true }
            }
          }),
        ctl.signal,
      )
      .catch((e) => {
        if (e.name !== 'AbortError') setAsk((s) => (s ? { ...s, error: e.message, done: true } : s))
      })
  }

  // keyboard: Ctrl+K focus, Tab switches mode, arrows move through results, Esc closes preview
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        input.current?.focus()
        input.current?.select()
      } else if (e.key === 'Escape') {
        if (selected !== null) setSelected(null)
        else if (q) setQ('')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [selected, q])

  function onInputKey(e: React.KeyboardEvent) {
    if (e.key === 'Tab') {
      e.preventDefault()
      setMode((m) => (m === 'search' ? 'ask' : 'search'))
      return
    }
    if (mode === 'ask') {
      if (e.key === 'Enter') runAsk()
      return
    }
    if (!results?.length) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setCursor((c) => Math.min(c + 1, results.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setCursor((c) => Math.max(c - 1, 0))
    } else if (e.key === 'Enter') {
      const r = results[cursor]
      if (e.ctrlKey) api.open(r.file_id)
      else setSelected(r.file_id)
    }
  }

  useEffect(() => {
    document.getElementById(`r-${cursor}`)?.scrollIntoView({ block: 'nearest' })
  }, [cursor])

  const noFolders = status !== null && sources.length === 0
  // the welcome screen only stands in for the idle state; it must never hide a search or an answer
  const empty = noFolders && (mode === 'search' ? results === null : ask === null)

  return (
    <div className="flex h-full">
      <Sidebar status={status} indexer={indexer} sources={sources} onChanged={refresh} />

      <main className="flex min-w-0 flex-1 flex-col">
        <div className="border-b border-ink-800 px-8 pt-6 pb-4">
          <div className="mx-auto max-w-3xl">
            <div className="flex items-center gap-3 rounded-2xl border border-ink-700 bg-ink-900 px-4 shadow-[0_8px_30px_-12px_rgba(0,0,0,0.6)] focus-within:border-brand/50">
              {mode === 'search' ? (
                searching ? (
                  <Loader2 size={18} className="shrink-0 animate-spin text-ink-400" />
                ) : (
                  <Search size={18} className="shrink-0 text-ink-400" />
                )
              ) : (
                <Sparkles size={18} className="shrink-0 text-brand" />
              )}
              <input
                ref={input}
                autoFocus
                value={q}
                onChange={(e) => setQ(e.target.value)}
                onKeyDown={onInputKey}
                placeholder={mode === 'search' ? 'Describe what you are looking for…' : 'Ask a question about your files…'}
                className="h-14 w-full bg-transparent text-[17px] outline-none placeholder:text-ink-600"
              />
              <div className="flex shrink-0 rounded-lg bg-ink-950 p-0.5 text-sm">
                {(['search', 'ask'] as Mode[]).map((m) => (
                  <button
                    key={m}
                    onClick={() => {
                      setMode(m)
                      input.current?.focus()
                    }}
                    className={`rounded-md px-3 py-1 capitalize ${mode === m ? 'bg-ink-700 text-ink-100' : 'text-ink-400 hover:text-ink-100'}`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>

            {mode === 'search' ? (
              <div className="mt-3 flex flex-wrap items-center gap-1.5 text-sm">
                {KINDS.map((k) => {
                  const on = kinds.includes(k)
                  return (
                    <button
                      key={k}
                      onClick={() => setKinds((ks) => (on ? ks.filter((x) => x !== k) : [...ks, k]))}
                      className={`rounded-full border px-3 py-1 ${on ? 'border-brand/60 bg-brand/10 text-brand' : 'border-ink-700 text-ink-300 hover:border-ink-600'}`}
                    >
                      {KIND_LABEL[k]}
                    </button>
                  )
                })}
                <span className="mx-1 h-4 w-px bg-ink-700" />
                <select
                  value={days ?? ''}
                  onChange={(e) => setDays(e.target.value ? Number(e.target.value) : null)}
                  className="rounded-full border border-ink-700 bg-ink-950 px-3 py-1 text-ink-300 outline-none"
                >
                  {PERIODS.map((p) => (
                    <option key={p.label} value={p.days ?? ''}>
                      {p.label}
                    </option>
                  ))}
                </select>
                <span className="ml-auto hidden text-xs text-ink-600 lg:inline">
                  ↑↓ move · Enter preview · Ctrl+Enter open · Tab ask
                </span>
              </div>
            ) : (
              <div className="mt-3 flex items-center gap-1.5 text-xs text-ink-600">
                <CornerDownLeft size={12} /> Enter to ask. Answers only use your files and cite them.
              </div>
            )}
          </div>
        </div>

        <div className="scroll-thin flex-1 overflow-y-auto">
          {empty ? (
            <Welcome />
          ) : mode === 'ask' ? (
            ask ? (
              <AskView state={ask} onPick={setSelected} />
            ) : (
              <Hints onPick={(t) => setQ(t)} />
            )
          ) : results === null ? (
            <Recent files={recent} onPick={setSelected} onExample={setQ} />
          ) : results.length === 0 ? (
            <p className="mx-auto max-w-3xl px-8 py-10 text-ink-400">
              {noFolders
                ? 'No folders added yet, so there is nothing to search. Add a folder on the left first.'
                : `Nothing matches “${q}”. Try describing it differently, or press Tab to ask instead.`}
            </p>
          ) : (
            <ul className="mx-auto max-w-3xl px-6 py-4">
              {results.map((r, i) => (
                <li key={r.file_id} id={`r-${i}`}>
                  <button
                    onClick={() => {
                      setCursor(i)
                      setSelected(r.file_id)
                    }}
                    onDoubleClick={() => api.open(r.file_id)}
                    className={`flex w-full gap-3.5 rounded-xl px-3 py-3 text-left ${
                      i === cursor ? 'bg-ink-850 ring-1 ring-ink-700' : 'hover:bg-ink-900'
                    } ${selected === r.file_id ? 'ring-brand/40' : ''}`}
                  >
                    {r.kind === 'image' ? (
                      <img
                        src={api.rawUrl(r.file_id)}
                        alt=""
                        loading="lazy"
                        className="h-12 w-12 shrink-0 rounded-lg border border-ink-800 object-cover"
                      />
                    ) : (
                      <KindIcon kind={r.kind} />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline gap-2">
                        <span className="truncate font-medium">{r.name}</span>
                        {r.page && <span className="shrink-0 text-xs text-ink-400">p. {r.page}</span>}
                        <span className="ml-auto shrink-0 text-xs text-ink-600">{fmtAgo(r.mtime)}</span>
                      </div>
                      <div className="truncate text-xs text-ink-600">{shortPath(r.path)}</div>
                      {r.snippet && (
                        <p
                          className="mt-1.5 line-clamp-2 text-sm text-ink-300"
                          dangerouslySetInnerHTML={{ __html: r.snippet }}
                        />
                      )}
                      <div className="mt-1.5 flex gap-1.5">
                        {r.matched_by.map((m) => (
                          <span
                            key={m}
                            className={`rounded px-1.5 py-px text-[10px] font-medium tracking-wide uppercase ${
                              m === 'meaning' ? 'bg-brand/10 text-brand' : 'bg-ink-800 text-ink-400'
                            }`}
                          >
                            {m === 'meaning' ? 'matched meaning' : 'matched words'}
                          </span>
                        ))}
                      </div>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </main>

      {selected !== null && (
        <Preview
          fileId={selected}
          highlight={mode === 'search' ? q : ask?.question}
          onClose={() => setSelected(null)}
          onPick={setSelected}
        />
      )}
    </div>
  )
}

function Welcome() {
  return (
    <div className="mx-auto max-w-xl px-8 py-16 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">Find anything on your PC by describing it</h1>
      <p className="mt-3 text-ink-400">
        Add a folder on the left. Second Brain reads your notes, PDFs, Word files, code and screenshots, and keeps up as
        they change. You can then search by meaning, not just exact words, or ask questions and get answers that cite
        your files.
      </p>
      <p className="mt-6 text-sm text-ink-600">Everything is indexed on this machine. Nothing is uploaded.</p>
    </div>
  )
}

function Hints({ onPick }: { onPick: (t: string) => void }) {
  return (
    <div className="mx-auto max-w-3xl px-8 py-8">
      <p className="mb-3 text-sm text-ink-400">Ask something your files can answer, for example:</p>
      <div className="flex flex-wrap gap-2">
        {['What did I write about binary search trees?', 'When is my rent due?', 'Which projects used FastAPI?'].map((t) => (
          <button
            key={t}
            onClick={() => onPick(t)}
            className="rounded-full border border-ink-700 px-3 py-1.5 text-sm text-ink-300 hover:border-brand/50 hover:text-ink-100"
          >
            {t}
          </button>
        ))}
      </div>
    </div>
  )
}

function Recent({
  files,
  onPick,
  onExample,
}: {
  files: RecentFile[]
  onPick: (id: number) => void
  onExample: (t: string) => void
}) {
  return (
    <div className="mx-auto max-w-3xl px-8 py-6">
      <div className="mb-6 flex flex-wrap items-center gap-2 text-sm">
        <span className="text-ink-400">Try:</span>
        {EXAMPLES.map((t) => (
          <button
            key={t}
            onClick={() => onExample(t)}
            className="rounded-full border border-ink-700 px-3 py-1 text-ink-300 hover:border-brand/50 hover:text-ink-100"
          >
            {t}
          </button>
        ))}
      </div>
      {files.length > 0 && (
        <>
          <h3 className="mb-2 text-[11px] font-medium tracking-wider text-ink-400 uppercase">Recently changed</h3>
          <ul className="grid grid-cols-1 gap-1 md:grid-cols-2">
            {files.map((f) => (
              <li key={f.file_id}>
                <button
                  onClick={() => onPick(f.file_id)}
                  className="flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left hover:bg-ink-900"
                >
                  <KindIcon kind={f.kind} size="sm" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm">{f.name}</span>
                    <span className="block truncate text-xs text-ink-600">
                      {fmtAgo(f.mtime)} · {shortPath(f.path)}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
