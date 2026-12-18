import {
  Bug,
  CalendarDays,
  Clock,
  Copy,
  FileText,
  FolderPlus,
  Gamepad2,
  ImagePlus,
  LayoutGrid,
  Loader2,
  MessageCircleQuestion,
  NotebookText,
  Search,
  SearchX,
  ShieldCheck,
  Sparkles,
  Wallet,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, fmtAgo, shortPath } from './api'
import type { IndexerState, Kind, RecentFile, Result, Source, Status, Understood } from './api'
import { AskView } from './components/AskView'
import { Duplicates } from './components/Duplicates'
import { Explore } from './components/Explore'
import type { AskState } from './components/AskView'
import { KIND_LABEL, KIND_STYLE, KindIcon } from './components/KindIcon'
import { Preview } from './components/Preview'
import { SectionHead } from './components/SectionHead'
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
const MATCH_DOT = { keyword: 'bg-ink-400', meaning: 'bg-brand', looks: 'bg-brand-2' }
const EXAMPLES = [
  { text: 'photo of minecraft', Icon: Gamepad2, tint: 'bg-emerald-400/10 text-emerald-300' },
  { text: 'screenshots from last week', Icon: CalendarDays, tint: 'bg-sky-400/10 text-sky-300' },
  { text: 'pdf of my sem 5 results', Icon: FileText, tint: 'bg-rose-400/10 text-rose-300' },
  { text: 'that screenshot with the error message', Icon: Bug, tint: 'bg-amber-400/10 text-amber-300' },
  { text: 'notes about dynamic programming', Icon: NotebookText, tint: 'bg-violet-400/10 text-violet-300' },
  { text: 'how much is my rent deposit?', Icon: Wallet, tint: 'bg-teal-400/10 text-teal-300' },
  { text: 'resume', Icon: FileText, tint: 'bg-indigo-400/10 text-indigo-300' },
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

  const home = mode === 'search' && results === null && !showDups && !pasted && !cat && !empty

  return (
    <div className="flex h-full">
      <Sidebar status={status} indexer={indexer} sources={sources} onChanged={refresh} />

      <main
        className="relative isolate flex min-w-0 flex-1 flex-col"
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
        <div className="aurora pointer-events-none absolute inset-x-0 top-0 -z-10 h-[28rem]" />
        {dragging && (
          <div className="pointer-events-none absolute inset-3 z-30 flex flex-col items-center justify-center gap-3 rounded-3xl border-2 border-dashed border-brand/60 bg-ink-950/85 text-lg text-ink-100 backdrop-blur-sm">
            <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-brand/15 text-brand">
              <ImagePlus size={26} />
            </span>
            Drop a picture to find ones that look like it
          </div>
        )}

        <header
          className={`px-8 transition-[padding] duration-500 ${
            home ? 'pt-[12vh] pb-8' : 'border-b border-ink-800/70 bg-ink-950/60 pt-5 pb-4 backdrop-blur-xl'
          }`}
        >
          <div className="mx-auto max-w-3xl">
            {home && <Greeting status={status} />}

            <div
              className={`flex items-center gap-3 rounded-2xl border border-ink-700 bg-ink-900/90 px-4 transition focus-within:border-brand/50 focus-within:ring-4 focus-within:ring-brand/10 shadow-[0_20px_50px_-20px_rgba(0,0,0,0.8)] backdrop-blur ${
                home ? 'h-16' : 'h-14'
              }`}
            >
              {mode === 'search' ? (
                searching ? (
                  <Loader2 size={19} className="shrink-0 animate-spin text-brand" />
                ) : (
                  <Search size={19} className="shrink-0 text-ink-400" />
                )
              ) : (
                <Sparkles size={19} className="shrink-0 text-brand-2" />
              )}
              {pasted && mode === 'search' && (
                <span className="flex shrink-0 animate-rise items-center gap-2 rounded-xl bg-brand/10 py-1 pr-1.5 pl-1 text-xs text-brand ring-1 ring-brand/25">
                  <img src={pasted.url} alt="Picture you searched with" className="h-9 w-9 rounded-lg object-cover" />
                  looks like this
                  <button onClick={clearPasted} aria-label="Clear picture" className="rounded-md p-0.5 hover:bg-brand/20">
                    <X size={13} />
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
                className={`h-full w-full bg-transparent outline-none placeholder:text-ink-600 ${home ? 'text-lg' : 'text-[16px]'}`}
              />
              {mode === 'search' && (
                <>
                  <button
                    onClick={() => filePick.current?.click()}
                    title="Search with a picture"
                    aria-label="Search with a picture"
                    className="shrink-0 rounded-lg p-2 text-ink-400 transition hover:bg-ink-800 hover:text-brand"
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
              <div className="flex shrink-0 rounded-xl bg-ink-950/80 p-1 text-sm ring-1 ring-ink-800">
                {(['search', 'ask'] as Mode[]).map((m) => (
                  <button
                    key={m}
                    onClick={() => {
                      setMode(m)
                      input.current?.focus()
                    }}
                    className={`rounded-lg px-3 py-1 font-medium capitalize transition ${
                      mode === m ? 'bg-ink-100 text-ink-950 shadow' : 'text-ink-400 hover:text-ink-100'
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>

            {mode === 'search' ? (
              <div className={`mt-3 flex flex-wrap items-center gap-1.5 text-[13px] ${home ? 'justify-center' : ''}`}>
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
                  const { Icon } = KIND_STYLE[k]
                  return (
                    <button
                      key={k}
                      onClick={() => setKinds((ks) => (on ? ks.filter((x) => x !== k) : [...ks, k]))}
                      aria-pressed={on}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 transition ${
                        on
                          ? 'border-brand/50 bg-brand/10 text-brand'
                          : 'border-ink-800 bg-ink-900/60 text-ink-300 hover:border-ink-600 hover:text-ink-100'
                      }`}
                    >
                      <Icon size={13} strokeWidth={1.9} />
                      {KIND_LABEL[k]}
                    </button>
                  )
                })}
                <span className="mx-1 h-4 w-px bg-ink-700" />
                <label className="relative inline-flex items-center">
                  <CalendarDays size={13} className="pointer-events-none absolute left-3 text-ink-400" />
                  <select
                    value={days ?? ''}
                    onChange={(e) => setDays(e.target.value ? Number(e.target.value) : null)}
                    aria-label="Time range"
                    className="appearance-none rounded-full border border-ink-800 bg-ink-900/60 py-1 pr-3 pl-8 text-ink-300 outline-none hover:border-ink-600"
                  >
                    {PERIODS.map((p) => (
                      <option key={p.label} value={p.days ?? ''}>
                        {p.label}
                      </option>
                    ))}
                  </select>
                </label>
                {!home && (
                  <span className="ml-auto hidden items-center gap-1 text-[11px] text-ink-600 2xl:flex">
                    <kbd>↑</kbd>
                    <kbd>↓</kbd> move <kbd>Enter</kbd> preview <kbd>Ctrl</kbd>+<kbd>Enter</kbd> open <kbd>Tab</kbd> ask
                  </span>
                )}
              </div>
            ) : (
              <div className="mt-3 flex items-center gap-1.5 text-xs text-ink-400">
                <kbd>Enter</kbd> to ask. Answers only use your files and cite them.
              </div>
            )}
          </div>
        </header>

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
              <Home files={recent} onPick={setSelected} onExample={setQ} onPicture={() => filePick.current?.click()}>
                <Explore
                  refreshKey={`${status?.files}-${status?.visual?.pictures}`}
                  onCategory={(key, label) => {
                    setCat({ key, label })
                    clearPasted()
                  }}
                  onDuplicates={() => setShowDups(true)}
                />
              </Home>
            )
          ) : results.length === 0 ? (
            <div className="mx-auto flex max-w-md animate-rise flex-col items-center px-8 py-20 text-center">
              <span className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-ink-900 text-ink-400 ring-1 ring-ink-800">
                <SearchX size={24} />
              </span>
              <p className="text-ink-300">
                {noFolders
                  ? 'No folders added yet, so there is nothing to search. Add a folder on the left first.'
                  : pasted
                    ? 'No pictures look like that one yet. Picture search fills in as your images are indexed.'
                    : `Nothing matches${q ? ` “${q}”` : ''}.`}
              </p>
              {!noFolders && !pasted && (
                <p className="mt-1 text-sm text-ink-600">
                  Try describing it differently, or press <kbd>Tab</kbd> to ask instead.
                </p>
              )}
            </div>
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
            <div className="mx-auto max-w-3xl px-6 py-5">
              <ResultCount n={results.length} />
              <ul className="space-y-1">
                {results.map((r, i) => (
                  <li key={r.file_id} id={`r-${i}`} className="animate-rise" style={{ animationDelay: `${Math.min(i, 12) * 25}ms` }}>
                    <button
                      onClick={() => {
                        setCursor(i)
                        setSelected(r.file_id)
                      }}
                      onDoubleClick={() => api.open(r.file_id)}
                      className={`group relative flex w-full gap-4 rounded-2xl border px-4 py-3.5 text-left transition ${
                        i === cursor
                          ? 'border-ink-700 bg-ink-900 shadow-[0_10px_30px_-18px_rgba(0,0,0,0.9)]'
                          : 'border-transparent hover:border-ink-800 hover:bg-ink-900/60'
                      }`}
                    >
                      {i === cursor && (
                        <span className="absolute top-4 bottom-4 left-0 w-[3px] rounded-full bg-gradient-to-b from-brand to-brand-2" />
                      )}
                      {r.kind === 'image' ? (
                        <img
                          src={api.thumbUrl(r.file_id)}
                          alt=""
                          loading="lazy"
                          className="h-14 w-14 shrink-0 rounded-xl border border-ink-800 object-cover"
                        />
                      ) : (
                        <KindIcon kind={r.kind} />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-baseline gap-2">
                          <span className="truncate font-medium text-ink-100">{r.name}</span>
                          {r.page && (
                            <span className="shrink-0 rounded bg-ink-800 px-1.5 text-[11px] text-ink-300">p. {r.page}</span>
                          )}
                          <span className="ml-auto shrink-0 text-xs text-ink-600">{fmtAgo(r.mtime)}</span>
                        </div>
                        <div className="truncate text-xs text-ink-600">{shortPath(r.path)}</div>
                        {r.snippet && (
                          <p
                            className="mt-1.5 line-clamp-2 text-sm leading-relaxed text-ink-300"
                            dangerouslySetInnerHTML={{ __html: r.snippet }}
                          />
                        )}
                        <div className="mt-2 flex gap-3">
                          {r.matched_by.map((m) => (
                            <span key={m} className="inline-flex items-center gap-1.5 text-[11px] text-ink-400">
                              <span className={`h-1.5 w-1.5 rounded-full ${MATCH_DOT[m]}`} />
                              {MATCH_LABEL[m]}
                            </span>
                          ))}
                        </div>
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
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

function Greeting({ status }: { status: Status | null }) {
  const h = new Date().getHours()
  const hello = h < 5 ? 'Up late' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
  const pics = status?.visual?.pictures ?? 0
  return (
    <div className="mb-7 animate-rise text-center">
      <h1 className="text-3xl font-semibold tracking-tight text-balance sm:text-[2.6rem] sm:leading-tight">
        {hello}.
        <br />
        <span className="text-gradient">What are you looking for?</span>
      </h1>
      <p className="mt-3 text-[15px] text-ink-400">
        {status
          ? `${status.files.toLocaleString()} files${pics ? `, including ${pics.toLocaleString()} pictures,` : ''} ready to search by words, meaning, or how they look.`
          : 'Waking up…'}
      </p>
    </div>
  )
}

function ResultCount({ n }: { n: number }) {
  return (
    <p className="mb-3 px-1 text-xs text-ink-600">
      {n} {n === 1 ? 'result' : 'results'}, best match first
    </p>
  )
}

function Chip({ icon, children, onClear }: { icon: React.ReactNode; children: React.ReactNode; onClear?: () => void }) {
  return (
    <span className="inline-flex animate-rise items-center gap-1.5 rounded-full bg-brand/10 px-2.5 py-1 text-brand ring-1 ring-brand/25">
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
  const mixed = !results.every((x) => x.matched_by.includes('looks'))
  return (
    <div className="mx-auto max-w-6xl px-6 py-5">
      <ResultCount n={results.length} />
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-5">
        {results.map((r, i) => (
          <li key={r.file_id} id={`r-${i}`} className="animate-rise" style={{ animationDelay: `${Math.min(i, 15) * 20}ms` }}>
            <button
              onClick={() => onPick(i)}
              onDoubleClick={() => api.open(r.file_id)}
              className={`group relative block aspect-[4/3] w-full overflow-hidden rounded-2xl bg-ink-900 ring-1 transition ${
                i === cursor ? 'ring-2 ring-brand/70' : 'ring-ink-800 hover:ring-ink-600'
              }`}
            >
              {r.kind === 'image' ? (
                <img
                  src={api.thumbUrl(r.file_id)}
                  alt={r.name}
                  loading="lazy"
                  className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.04]"
                />
              ) : (
                <span className="flex h-full flex-col items-center justify-center gap-2 px-3">
                  <KindIcon kind={r.kind} />
                  <span className="w-full truncate text-center text-xs text-ink-300">{r.name}</span>
                </span>
              )}
              <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/85 via-black/40 to-transparent px-3 pt-8 pb-2.5 text-left opacity-0 transition group-hover:opacity-100 group-focus-visible:opacity-100">
                <span className="block truncate text-xs font-medium text-white">{r.name}</span>
                <span className="block text-[11px] text-white/70">{fmtAgo(r.mtime)}</span>
              </span>
              {r.matched_by.includes('looks') && mixed && (
                <span className="absolute top-2 left-2 rounded-full bg-black/55 px-2 py-0.5 text-[10px] font-medium text-brand backdrop-blur">
                  looks like it
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Welcome() {
  return (
    <div className="mx-auto max-w-xl animate-rise px-8 py-20 text-center">
      <span className="mx-auto mb-6 flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-brand to-brand-2 text-ink-950 shadow-[0_10px_40px_-10px] shadow-brand/50">
        <FolderPlus size={28} />
      </span>
      <h1 className="text-3xl font-semibold tracking-tight">
        Find anything on your PC <span className="text-gradient">by describing it</span>
      </h1>
      <p className="mt-4 leading-relaxed text-ink-400">
        Add a folder on the left. Second Brain reads your notes, PDFs, Word files, code and screenshots, and keeps up as
        they change. Then search by meaning, not just exact words, or ask questions and get answers that cite your files.
      </p>
      <p className="mt-6 inline-flex items-center gap-2 rounded-full bg-ink-900 px-3 py-1.5 text-xs text-ink-400 ring-1 ring-ink-800">
        <ShieldCheck size={13} className="text-brand" /> Everything stays on this machine. Nothing is uploaded.
      </p>
    </div>
  )
}

function Hints({ onPick }: { onPick: (t: string) => void }) {
  return (
    <div className="mx-auto max-w-3xl animate-rise px-8 py-8">
      <p className="mb-3 text-sm text-ink-400">Ask something your files can answer, for example:</p>
      <div className="grid gap-2 sm:grid-cols-3">
        {['What did I write about binary search trees?', 'When is my rent due?', 'Which projects used FastAPI?'].map((t) => (
          <button
            key={t}
            onClick={() => onPick(t)}
            className="flex items-start gap-2.5 rounded-2xl border border-ink-800 bg-ink-900/60 p-3.5 text-left text-sm text-ink-300 transition hover:-translate-y-0.5 hover:border-brand-2/40 hover:text-ink-100"
          >
            <MessageCircleQuestion size={16} className="mt-0.5 shrink-0 text-brand-2" />
            {t}
          </button>
        ))}
      </div>
    </div>
  )
}

function Home({
  files,
  onPick,
  onExample,
  onPicture,
  children,
}: {
  files: RecentFile[]
  onPick: (id: number) => void
  onExample: (t: string) => void
  onPicture: () => void
  children?: React.ReactNode
}) {
  return (
    <div className="mx-auto max-w-5xl px-8 pb-10">
      <div className="mb-10 grid animate-rise grid-cols-2 gap-2.5 lg:grid-cols-4">
        {EXAMPLES.map(({ text, Icon, tint }) => (
          <button
            key={text}
            onClick={() => onExample(text)}
            className="group flex items-center gap-3 rounded-2xl border border-ink-800 bg-ink-900/50 px-3.5 py-3 text-left text-sm text-ink-300 transition hover:-translate-y-0.5 hover:border-ink-700 hover:bg-ink-900 hover:text-ink-100"
          >
            <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${tint}`}>
              <Icon size={15} />
            </span>
            <span className="line-clamp-2">{text}</span>
          </button>
        ))}
        <button
          onClick={onPicture}
          className="group flex items-center gap-3 rounded-2xl border border-dashed border-brand/30 bg-brand/5 px-3.5 py-3 text-left text-sm text-ink-300 transition hover:-translate-y-0.5 hover:border-brand/60 hover:text-ink-100"
        >
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-brand/15 text-brand">
            <ImagePlus size={15} />
          </span>
          <span>
            Search with a picture
            <span className="block text-xs text-ink-600">paste, drop or pick one</span>
          </span>
        </button>
      </div>

      {children}

      {files.length > 0 && (
        <section>
          <SectionHead icon={<Clock size={13} />}>Recently changed</SectionHead>
          <ul className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
            {files.map((f) => (
              <li key={f.file_id}>
                <button
                  onClick={() => onPick(f.file_id)}
                  className="flex w-full items-center gap-3 rounded-xl border border-transparent px-2.5 py-2 text-left transition hover:border-ink-800 hover:bg-ink-900/70"
                >
                  {f.kind === 'image' ? (
                    <img src={api.thumbUrl(f.file_id)} alt="" loading="lazy" className="h-9 w-9 rounded-lg object-cover" />
                  ) : (
                    <KindIcon kind={f.kind} />
                  )}
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm text-ink-100">{f.name}</span>
                    <span className="block truncate text-xs text-ink-600">
                      {fmtAgo(f.mtime)} · {shortPath(f.path)}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
