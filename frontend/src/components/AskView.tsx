import { AlertTriangle, Sparkles } from 'lucide-react'
import { Fragment } from 'react'
import type { AskSource } from '../api'
import { shortPath } from '../api'
import { KindIcon } from './KindIcon'

export interface AskState {
  question: string
  sources: AskSource[]
  answer: string
  provider: string | null
  noLlm: boolean
  error: string | null
  done: boolean
}

interface Props {
  state: AskState
  onPick: (id: number) => void
}

export function AskView({ state, onPick }: Props) {
  const byN = new Map(state.sources.map((s) => [s.n, s]))
  return (
    <div className="mx-auto max-w-3xl px-8 py-6">
      <div className="mb-4 flex items-center gap-2 text-xs text-ink-400">
        <Sparkles size={13} className="text-brand" />
        {state.provider ? `Answer from your files · ${state.provider}` : 'Answer from your files'}
      </div>

      {state.noLlm ? (
        <div className="mb-6 rounded-xl border border-ink-800 bg-ink-900 px-4 py-3 text-sm text-ink-300">
          No AI model is connected, so here are the passages that best match your question. For written answers,
          click <span className="text-ink-100">Add key</span> at the bottom left and paste an xAI (Grok) or Groq key,
          or start Ollama.
        </div>
      ) : (
        <div
          className={`mb-6 text-[15px] leading-7 whitespace-pre-wrap text-ink-100 ${state.done ? '' : 'caret'}`}
        >
          {state.answer ? <Cited text={state.answer} byN={byN} onPick={onPick} /> : !state.done && <span className="text-ink-400">Reading your files…</span>}
        </div>
      )}

      {state.error && (
        <div className="mb-6 flex items-start gap-2 rounded-lg bg-rose-400/10 px-3 py-2 text-sm text-rose-200">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" />
          {state.error}
        </div>
      )}

      {state.sources.length > 0 && (
        <>
          <h3 className="mb-2 text-[11px] font-medium tracking-wider text-ink-400 uppercase">Sources</h3>
          <ol className="space-y-2">
            {state.sources.map((s) => (
              <li key={s.n}>
                <button
                  id={`src-${s.n}`}
                  onClick={() => onPick(s.file_id)}
                  className="w-full rounded-xl border border-ink-800 bg-ink-900 px-4 py-3 text-left hover:border-ink-700"
                >
                  <div className="mb-1.5 flex items-center gap-2.5">
                    <span className="flex h-5 min-w-5 items-center justify-center rounded bg-brand/15 px-1 text-xs font-medium text-brand">
                      {s.n}
                    </span>
                    <KindIcon kind={s.kind} size="sm" />
                    <span className="truncate text-sm font-medium">{s.name}</span>
                    {s.page && <span className="text-xs text-ink-400">p. {s.page}</span>}
                    <span className="ml-auto truncate text-xs text-ink-600">{shortPath(s.path)}</span>
                  </div>
                  <p className="line-clamp-3 text-sm text-ink-300">{s.text}</p>
                </button>
              </li>
            ))}
          </ol>
        </>
      )}
    </div>
  )
}

/** Turns [1] and [2][3] in the answer into buttons that open the cited file. */
function Cited({ text, byN, onPick }: { text: string; byN: Map<number, AskSource>; onPick: (id: number) => void }) {
  const parts = text.split(/(\[\d+\])/g)
  return (
    <>
      {parts.map((p, i) => {
        const m = p.match(/^\[(\d+)\]$/)
        const src = m ? byN.get(Number(m[1])) : undefined
        if (!src) return <Fragment key={i}>{p.replace(/\*\*(.+?)\*\*/g, '$1')}</Fragment>
        return (
          <button
            key={i}
            title={`${src.name}${src.page ? `, page ${src.page}` : ''}`}
            onClick={() => onPick(src.file_id)}
            className="mx-0.5 inline-flex h-[18px] min-w-[18px] -translate-y-px items-center justify-center rounded bg-brand/15 px-1 align-middle text-[11px] font-medium text-brand hover:bg-brand/30"
          >
            {src.n}
          </button>
        )
      })}
    </>
  )
}
