import { FolderOpen, Loader2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, fmtAgo, fmtSize } from '../api'
import type { DupFile } from '../api'

/** Near-identical pictures side by side. Nothing is deleted here: you decide in Explorer. */
export function Duplicates({ onPick }: { onPick: (id: number) => void }) {
  const [groups, setGroups] = useState<DupFile[][] | null>(null)

  useEffect(() => {
    api.duplicates().then(setGroups).catch(() => setGroups([]))
  }, [])

  if (groups === null) return <Loader2 size={16} className="m-8 animate-spin text-ink-400" />
  if (!groups.length) return <p className="px-8 py-10 text-ink-400">No near-duplicate pictures found.</p>
  return (
    <div className="mx-auto max-w-5xl px-6 py-4">
      <p className="mb-4 text-sm text-ink-400">
        Pictures that look almost the same, oldest first. Keep the one you like and remove the rest in Explorer.
      </p>
      <ul className="space-y-4">
        {groups.map((g) => (
          <li key={g[0].id} className="rounded-xl border border-ink-800 bg-ink-900 p-3">
            <div className="flex gap-3 overflow-x-auto pb-1">
              {g.map((f) => (
                <div key={f.id} className="w-48 shrink-0">
                  <button onClick={() => onPick(f.id)} className="block w-full">
                    <img
                      src={api.thumbUrl(f.id)}
                      alt={f.name}
                      loading="lazy"
                      className="aspect-video w-full rounded-lg border border-ink-800 object-cover hover:border-brand/50"
                    />
                  </button>
                  <div className="mt-1.5 flex items-center gap-1">
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs">{f.name}</div>
                      <div className="text-[11px] text-ink-400">
                        {fmtSize(f.size)} · {fmtAgo(f.mtime)}
                      </div>
                    </div>
                    <button
                      onClick={() => api.open(f.id, true)}
                      title="Show in folder"
                      aria-label={`Show ${f.name} in folder`}
                      className="rounded p-1 text-ink-400 hover:bg-ink-800 hover:text-ink-100"
                    >
                      <FolderOpen size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
