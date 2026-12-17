import { Copy, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, fmtSize } from '../api'
import type { Explore as ExploreData } from '../api'

interface Props {
  refreshKey: unknown
  onCategory: (key: string, label: string) => void
  onDuplicates: () => void
}

/** Home screen: your pictures, already sorted by what they show. */
export function Explore({ refreshKey, onCategory, onDuplicates }: Props) {
  const [data, setData] = useState<ExploreData | null>(null)

  useEffect(() => {
    api.explore().then(setData).catch(() => {})
  }, [refreshKey])

  if (!data || (!data.categories.length && !data.duplicates.groups)) return null
  return (
    <section className="mb-8">
      <h3 className="mb-3 flex items-center gap-1.5 text-[11px] font-medium tracking-wider text-ink-400 uppercase">
        <Sparkles size={12} className="text-brand" /> Your pictures, sorted automatically
      </h3>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {data.categories.map((c) => (
          <button
            key={c.key}
            onClick={() => onCategory(c.key, c.label)}
            className="group overflow-hidden rounded-xl border border-ink-800 bg-ink-900 text-left transition hover:-translate-y-0.5 hover:border-brand/40"
          >
            <div className="grid aspect-[4/3] grid-cols-2 grid-rows-2 gap-px bg-ink-800">
              {[0, 1, 2, 3].map((i) =>
                c.covers[i] ? (
                  <img
                    key={i}
                    src={api.thumbUrl(c.covers[i])}
                    alt=""
                    loading="lazy"
                    className="h-full w-full object-cover opacity-90 transition group-hover:opacity-100"
                  />
                ) : (
                  <div key={i} className="bg-ink-900" />
                ),
              )}
            </div>
            <div className="flex items-baseline justify-between px-3 py-2">
              <span className="truncate text-sm font-medium">{c.label}</span>
              <span className="text-xs text-ink-400">{c.count}</span>
            </div>
          </button>
        ))}
        {data.duplicates.groups > 0 && (
          <button
            onClick={onDuplicates}
            className="flex flex-col justify-between rounded-xl border border-dashed border-amber-400/30 bg-amber-400/5 p-4 text-left transition hover:-translate-y-0.5 hover:border-amber-400/60"
          >
            <Copy size={20} className="text-amber-300" />
            <div>
              <div className="text-sm font-medium text-amber-100">{data.duplicates.files} near-duplicates</div>
              <div className="mt-0.5 text-xs text-amber-200/70">
                in {data.duplicates.groups} groups · {fmtSize(data.duplicates.bytes)} you could free
              </div>
            </div>
          </button>
        )}
      </div>
    </section>
  )
}
