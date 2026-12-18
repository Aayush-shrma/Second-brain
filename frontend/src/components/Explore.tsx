import { Copy, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, fmtSize } from '../api'
import type { Explore as ExploreData } from '../api'
import { SectionHead } from './SectionHead'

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
    <section className="mb-10">
      <SectionHead icon={<Sparkles size={13} />} right="sorted by what they show, on this PC">
        Your pictures
      </SectionHead>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {data.categories.map((c, n) => (
          <button
            key={c.key}
            onClick={() => onCategory(c.key, c.label)}
            className="group relative aspect-[4/3] animate-rise overflow-hidden rounded-2xl bg-ink-900 text-left ring-1 ring-ink-800 transition hover:-translate-y-0.5 hover:ring-brand/40 hover:shadow-[0_18px_40px_-20px] hover:shadow-brand/30"
            style={{ animationDelay: `${n * 30}ms` }}
          >
            <div className="grid h-full grid-cols-3 grid-rows-2 gap-0.5">
              {[0, 1, 2].map((i) =>
                c.covers[i] ? (
                  <img
                    key={i}
                    src={api.thumbUrl(c.covers[i])}
                    alt=""
                    loading="lazy"
                    className={`h-full w-full object-cover transition duration-500 group-hover:scale-105 ${i === 0 ? 'col-span-2 row-span-2' : ''}`}
                  />
                ) : (
                  <div key={i} className={`bg-ink-850 ${i === 0 ? 'col-span-2 row-span-2' : ''}`} />
                ),
              )}
            </div>
            <div className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-2 bg-gradient-to-t from-black/90 via-black/50 to-transparent px-3 pt-10 pb-2.5">
              <span className="truncate text-sm font-semibold text-white">{c.label}</span>
              <span className="shrink-0 rounded-full bg-white/15 px-2 py-0.5 text-[11px] text-white/90 backdrop-blur">
                {c.count}
              </span>
            </div>
          </button>
        ))}
        {data.duplicates.groups > 0 && (
          <button
            onClick={onDuplicates}
            className="group flex aspect-[4/3] animate-rise flex-col justify-between rounded-2xl bg-gradient-to-br from-amber-400/15 via-amber-400/5 to-transparent p-4 text-left ring-1 ring-amber-400/25 transition hover:-translate-y-0.5 hover:ring-amber-400/60"
          >
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-400/15 text-amber-300">
              <Copy size={19} />
            </span>
            <div>
              <div className="font-semibold text-amber-100">{data.duplicates.files} near-duplicates</div>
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
