import { CalendarDays, Copy, CornerDownLeft, ImagePlus, LayoutGrid, Loader2, Search, Sparkles, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, fmtAgo, shortPath } from './api'
import type { IndexerState, Kind, RecentFile, Result, Source, Status, Understood } from './api'
import { AskView } from './components/AskView'
import { Duplicates } from './components/Duplicates'
import { Explore } from './components/Explore'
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
const MATCH_LABEL = { keyword: 'matched words', meaning: 'matched meaning', looks: 'matched picture' }
const EXAMPLES = [
  'photo of minecraft',
  'screenshots from last week',
  'pdf of my sem 5 results',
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
  const [cat, setCat] = useState<{ key: string; label: string } | null>(null)
  const [pasted, setPasted] = useState<{ blob: Blob; url: string } | null>(null)
  const [showDups, setShowDups] = useState(false)
  const [understood, setUnderstood] = useState<Understood | null>(null)
  const [dragging, setDragging] = useState(false)
  const filePick = useRef<HTMLInputElement>(null)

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
    if (!query && !cat && !pasted) {
      setResults(null)
      setUnderstood(null)
      return
    }
    const ctl = new AbortController()
    const t = setTimeout(() => {
      setSearching(true)
      const req = pasted
        ? api.searchImage(pasted.blob, ctl.signal).then((r) => ({ ...r, understood: null }))
        : api.search(query, kinds, days, cat?.key ?? null, ctl.signal)
      req
        .then((r) => {
          setResults(r.results)
          setUnderstood(r.understood)
          setCursor(0)
        })
        .catch(() => {})
        .finally(() => setSearching(false))
    }, 160)
    return () => {
      clearTimeout(t)
      ctl.abort()
    }
  }, [q, kinds, days, mode, cat, pasted, indexer?.state === 'idle'])

  function searchByImage(file: File | Blob | null | undefined) {
    if (!file || !file.type.startsWith('image/')) return false
    if (pasted) URL.revokeObjectURL(pasted.url)
    setPasted({ blob: file, url: URL.createObjectURL(file) })
    setQ('')
    setCat(null)
    setShowDups(false)
    setMode('search')
    return true
  }

  function clearPasted() {
    if (pasted) URL.revokeObjectURL(pasted.url)
    setPasted(null)
  }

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
        else {
          clearPasted()
          setCat(null)
          setShowDups(false)
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [selected, q, pasted])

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

      <main
        className="relative flex min-w-0 flex-1 flex-col"
        onDragOver={(e) => {
          if (e.dataTransfer.types.includes('Files')) {
            e.preventDefault()
            setDragging(true)
          }
        }}
        onDragLeave={(e) => e.currentTarget === e.target && setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          searchByImage(e.dataTransfer.files[0])
        }}
      >
        {dragging && (
          <div className="pointer-events-none absolute inset-3 z-30 flex items-center justify-center rounded-2xl border-2 border-dashed border-brand/60 bg-ink-950/85 text-lg text-brand">
            <ImagePlus className="mr-2" /> Drop a picture to find ones that look like it
          </div>
        )}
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
              {pasted && mode === 'search' && (
                <span className="flex shrink-0 items-center gap-1.5 rounded-lg bg-brand/10 py-1 pr-1 pl-1 text-xs text-brand">
                  <img src={pasted.url} alt="Picture you searched with" className="h-8 w-8 rounded object-cover" />
                  looks like this
                  <button onClick={clearPasted} aria-label="Clear picture" className="rounded p-0.5 hover:bg-brand/20">
                    <X size={12} />
                  </button>
                </span>
              )}
              <input
                ref={input}
                autoFocus
                value={q}
                onChange={(e) => {
                  setQ(e.target.value)
                  if (e.target.value) clearPasted()
                }}
                onKeyDown={onInputKey}
                onPaste={(e) => {
                  const img = Array.from(e.clipboardData.files).find((f) => f.type.startsWith('image/'))
                  if (img && searchByImage(img)) e.preventDefault()
                }}
                placeholder={
                  mode === 'search'
                    ? pasted
                      ? ''
                      : 'Describe it, or paste / drop a picture…'
                    : 'Ask a question about your files…'
                }
                className="h-14 w-full bg-transparent text-[17px] outline-none placeholder:text-ink-600"
              />
              {mode === 'search' && (
                <>
                  <button
                    onClick={() => filePick.current?.click()}
                    title="Search with a picture"
                    aria-label="Search with a picture"
                    className="shrink-0 rounded-lg p-1.5 text-ink-400 hover:bg-ink-800 hover:text-brand"
                  >
                    <ImagePlus size={18} />
                  </button>
                  <input
                    ref={filePick}
                    type="file"
                    accept="image/*"
                    hidden
                    onChange={(e) => {
                      searchByImage(e.target.files?.[0])
                      e.target.value = ''
                    }}
                  />
                </>
              )}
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
                {cat && (
                  <Chip icon={<LayoutGrid size={12} />} onClear={() => setCat(null)}>
                    {cat.label}
                  </Chip>
                )}
                {showDups && (
                  <Chip icon={<Copy size={12} />} onClear={() => setShowDups(false)}>
                    Near-duplicates
                  </Chip>
                )}
                {understood?.when && <Chip icon={<CalendarDays size={12} />}>{understood.when}</Chip>}
                {understood?.kind && !kinds.length && (
                  <Chip icon={<Sparkles size={12} />}>{KIND_LABEL[understood.kind]} first</Chip>
                )}
                {(cat || showDups || understood?.when || (understood?.kind && !kinds.length)) && (
                  <span className="mx-1 h-4 w-px bg-ink-700" />
                )}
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
            showDups ? (
              <Duplicates onPick={setSelected} />
            ) : (
              <Recent files={recent} onPick={setSelected} onExample={setQ}>
                <Explore
                  refreshKey={`${status?.files}-${status?.visual?.pictures}`}
                  onCategory={(key, label) => {
                    setCat({ key, label })
                    clearPasted()
                  }}
                  onDuplicates={() => setShowDups(true)}
                />
              </Recent>
            )
          ) : results.length === 0 ? (
            <p className="mx-auto max-w-3xl px-8 py-10 text-ink-400">
              {noFolders
                ? 'No folders added yet, so there is nothing to search. Add a folder on the left first.'
                : pasted
                  ? 'No pictures look like that one yet. Picture search fills in as your images are indexed.'
                  : `Nothing matches${q ? ` “${q}”` : ''}. Try describing it differently, or press Tab to ask instead.`}
            </p>
          ) : understood?.kind === 'image' ||
            results.filter((r) => r.kind === 'image').length >= results.length * 0.6 ? (
            <PhotoGrid
              results={results}
              cursor={cursor}
              onPick={(i) => {
                setCursor(i)
                setSelected(results[i].file_id)
              }}
            />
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
                        src={api.thumbUrl(r.file_id)}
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
                              m === 'keyword' ? 'bg-ink-800 text-ink-400' : 'bg-brand/10 text-brand'
                            }`}
                          >
                            {MATCH_LABEL[m]}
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

function Chip({ icon, children, onClear }: { icon: React.ReactNode; children: React.ReactNode; onClear?: () => void }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-brand/10 px-2.5 py-1 text-brand">
      {icon}
      {children}
      {onClear && (
        <button onClick={onClear} aria-label="Remove filter" className="-mr-1 rounded-full p-0.5 hover:bg-brand/20">
          <X size={12} />
        </button>
      )}
    </span>
  )
}

/** Picture-heavy results as a gallery instead of a list. */
function PhotoGrid({ results, cursor, onPick }: { results: Result[]; cursor: number; onPick: (i: number) => void }) {
  return (
    <ul className="mx-auto grid max-w-6xl grid-cols-2 gap-2 px-6 py-4 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-5">
      {results.map((r, i) => (
        <li key={r.file_id} id={`r-${i}`}>
          <button
            onClick={() => onPick(i)}
            onDoubleClick={() => api.open(r.file_id)}
            className={`group relative block aspect-[4/3] w-full overflow-hidden rounded-xl border bg-ink-900 ${
              i === cursor ? 'border-brand/70 ring-2 ring-brand/30' : 'border-ink-800 hover:border-ink-600'
            }`}
          >
            {r.kind === 'image' ? (
              <img
                src={api.thumbUrl(r.file_id)}
                alt={r.name}
                loading="lazy"
                className="h-full w-full object-cover transition duration-300 group-hover:scale-[1.03]"
              />
            ) : (
              <span className="flex h-full items-center justify-center">
                <KindIcon kind={r.kind} />
              </span>
            )}
            <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/85 to-transparent px-2.5 pt-6 pb-2 text-left opacity-0 transition group-hover:opacity-100 group-focus-visible:opacity-100">
              <span className="block truncate text-xs font-medium text-white">{r.name}</span>
              <span className="block text-[11px] text-white/70">{fmtAgo(r.mtime)}</span>
            </span>
            {r.matched_by.includes('looks') && !results.every((x) => x.matched_by.includes('looks')) && (
              <span className="absolute top-2 left-2 rounded bg-black/60 px-1.5 py-px text-[10px] font-medium tracking-wide text-brand uppercase backdrop-blur">
                looks like it
              </span>
            )}
          </button>
        </li>
      ))}
    </ul>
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
  children,
}: {
  files: RecentFile[]
  onPick: (id: number) => void
  onExample: (t: string) => void
  children?: React.ReactNode
}) {
  return (
    <div className="mx-auto max-w-5xl px-8 py-6">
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
      {children}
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
                  {f.kind === 'image' ? (
                    <img src={api.thumbUrl(f.file_id)} alt="" loading="lazy" className="h-7 w-7 rounded-md object-cover" />
                  ) : (
                    <KindIcon kind={f.kind} size="sm" />
                  )}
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
