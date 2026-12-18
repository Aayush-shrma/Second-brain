import type { ReactNode } from 'react'

export function SectionHead({ icon, children, right }: { icon: ReactNode; children: ReactNode; right?: ReactNode }) {
  return (
    <h3 className="mb-3 flex items-center gap-2 text-[13px] font-medium text-ink-300">
      <span className="text-brand">{icon}</span>
      {children}
      {right && <span className="ml-auto text-xs font-normal text-ink-600">{right}</span>}
    </h3>
  )
}
