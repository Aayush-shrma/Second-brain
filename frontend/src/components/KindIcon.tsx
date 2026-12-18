import { Braces, FileCode2, FileText, Image, NotebookText } from 'lucide-react'
import type { Kind } from '../api'

export const KIND_STYLE = {
  doc: { Icon: NotebookText, cls: 'text-sky-300 bg-sky-400/10' },
  pdf: { Icon: FileText, cls: 'text-rose-300 bg-rose-400/10' },
  image: { Icon: Image, cls: 'text-amber-300 bg-amber-400/10' },
  code: { Icon: FileCode2, cls: 'text-violet-300 bg-violet-400/10' },
  data: { Icon: Braces, cls: 'text-teal-300 bg-teal-400/10' },
} as const

export const KIND_LABEL: Record<Kind, string> = {
  doc: 'Docs',
  pdf: 'PDFs',
  image: 'Images',
  code: 'Code',
  data: 'Data',
}

export function KindIcon({ kind, size = 'md' }: { kind: Kind; size?: 'sm' | 'md' }) {
  const { Icon, cls } = KIND_STYLE[kind] ?? KIND_STYLE.doc
  const box = size === 'sm' ? 'h-7 w-7 rounded-md' : 'h-9 w-9 rounded-lg'
  return (
    <span className={`inline-flex shrink-0 items-center justify-center ${box} ${cls}`}>
      <Icon size={size === 'sm' ? 14 : 17} strokeWidth={1.8} />
    </span>
  )
}
