export type Kind = 'doc' | 'pdf' | 'image' | 'code' | 'data'

export interface Result {
  file_id: number
  name: string
  path: string
  kind: Kind
  ext: string
  size: number
  mtime: number
  page: number | null
  snippet: string
  score: number
  matched_by: ('keyword' | 'meaning' | 'looks')[]
}

export interface Understood {
  query: string
  when: string | null
  kind: Kind | null
}

export interface Category {
  key: string
  label: string
  count: number
  covers: number[]
}

export interface Explore {
  categories: Category[]
  duplicates: { groups: number; files: number; bytes: number }
}

export interface DupFile {
  id: number
  name: string
  path: string
  size: number
  mtime: number
}

export interface RecentFile {
  file_id: number
  name: string
  path: string
  kind: Kind
  ext: string
  size: number
  mtime: number
}

export interface Source {
  id: number
  path: string
  files: number
  bytes: number
  errors: number
  exists: boolean
}

export interface IndexerState {
  state: 'idle' | 'scanning' | 'indexing'
  queued: number
  done: number
  current: string | null
  last_error: string | null
  version: number
}

export interface Status {
  files: number
  chunks: number
  errors: number
  by_kind: Partial<Record<Kind, number>>
  indexer: IndexerState
  embeddings: { enabled: boolean; loaded: boolean; error: string | null }
  visual?: { enabled: boolean; loaded: boolean; error: string | null; pictures: number }
  llm: { name: 'xai' | 'groq' | 'ollama' | null; model: string | null }
}

export interface FileDetail extends RecentFile {
  text: string
  status: string
  error: string | null
}

export interface Similar {
  file_id: number
  name: string
  path: string
  kind: Kind
  score: number
}

export interface AskSource {
  n: number
  file_id: number
  name: string
  path: string
  kind: Kind
  page: number | null
  text: string
}

export type AskEvent =
  | { type: 'sources'; sources: AskSource[] }
  | { type: 'provider'; name: string; model: string }
  | { type: 'token'; text: string }
  | { type: 'no_llm' }
  | { type: 'error'; message: string }
  | { type: 'done' }

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = res.statusText
    try {
      msg = (await res.json()).detail ?? msg
    } catch {
      /* not json */
    }
    throw new Error(msg)
  }
  return res.json()
}

export const api = {
  status: () => fetch('/api/status').then(json<Status>),
  sources: () => fetch('/api/sources').then(json<Source[]>),
  suggestions: () => fetch('/api/sources/suggestions').then(json<string[]>),
  addSource: (path: string) =>
    fetch('/api/sources', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    }).then(json<{ id: number; path: string }>),
  removeSource: (id: number) => fetch(`/api/sources/${id}`, { method: 'DELETE' }).then(json),
  setKey: (key: string) =>
    fetch('/api/llm/key', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key }),
    }).then(json<{ name: string; model: string }>),
  clearKey: () => fetch('/api/llm/key', { method: 'DELETE' }).then(json),
  rescan: (id: number) => fetch(`/api/sources/${id}/rescan`, { method: 'POST' }).then(json),
  search: (q: string, kinds: Kind[], days: number | null, cat: string | null, signal?: AbortSignal) => {
    const p = new URLSearchParams({ q, limit: '60' })
    kinds.forEach((k) => p.append('kind', k))
    if (days) p.set('days', String(days))
    if (cat) p.set('cat', cat)
    return fetch(`/api/search?${p}`, { signal }).then(json<{ q: string; understood: Understood; results: Result[] }>)
  },
  searchImage: (img: Blob, signal?: AbortSignal) =>
    fetch('/api/search/image', { method: 'POST', body: img, signal }).then(json<{ results: Result[] }>),
  explore: () => fetch('/api/explore').then(json<Explore>),
  duplicates: () => fetch('/api/duplicates').then(json<DupFile[][]>),
  thumbUrl: (id: number) => `/api/files/${id}/thumb`,
  recent: () => fetch('/api/files/recent').then(json<RecentFile[]>),
  file: (id: number) => fetch(`/api/files/${id}`).then(json<FileDetail>),
  similar: (id: number) => fetch(`/api/files/${id}/similar`).then(json<Similar[]>),
  open: (id: number, reveal = false) =>
    fetch(`/api/files/${id}/open?reveal=${reveal}`, { method: 'POST' }).then(json),
  rawUrl: (id: number) => `/api/files/${id}/raw`,

  async ask(question: string, onEvent: (e: AskEvent) => void, signal: AbortSignal) {
    const res = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
      signal,
    })
    if (!res.ok || !res.body) throw new Error(`Ask failed: ${res.status}`)
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
    let buf = ''
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      buf += value
      let i
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const line = buf.slice(0, i)
        buf = buf.slice(i + 2)
        if (line.startsWith('data: ')) onEvent(JSON.parse(line.slice(6)))
      }
    }
  },
}

export function fmtSize(b: number) {
  if (b < 1024) return `${b} B`
  if (b < 1024 ** 2) return `${(b / 1024).toFixed(0)} KB`
  if (b < 1024 ** 3) return `${(b / 1024 ** 2).toFixed(1)} MB`
  return `${(b / 1024 ** 3).toFixed(1)} GB`
}

export function fmtAgo(ts: number) {
  const s = Date.now() / 1000 - ts
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  if (s < 86400 * 30) return `${Math.floor(s / 86400)}d ago`
  return new Date(ts * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

export function shortPath(p: string) {
  const parts = p.split(/[\\/]/)
  parts.pop()
  return parts.length > 4 ? `…\\${parts.slice(-3).join('\\')}` : parts.join('\\')
}
