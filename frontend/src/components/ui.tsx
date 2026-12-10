import type { ReactNode } from 'react'
import { ArrowRight, ChevronRight, Layers3 } from 'lucide-react'
export const go = (path: string) => {
  window.location.hash = path
}
export function Header({
  title,
  description,
  action,
}: {
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {action}
    </header>
  )
}
export function Empty({
  title,
  children,
}: {
  title: string
  children?: ReactNode
}) {
  return (
    <div className="empty">
      <Layers3 size={24} />
      <strong>{title}</strong>
      {children && <span>{children}</span>}
    </div>
  )
}
export function Notice({ text }: { text?: string | null }) {
  return text ? (
    <p role="status" className="notice">
      {text}
    </p>
  ) : null
}
export function Loading({ error }: { error?: string }) {
  return (
    <p role="status" className="muted">
      {error || 'Загрузка…'}
    </p>
  )
}
export function LinkButton({
  to,
  children,
}: {
  to: string
  children: ReactNode
}) {
  return (
    <a className="btn primary" href={'#' + to}>
      {children}
      <ArrowRight size={16} />
    </a>
  )
}
export function RowLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <a className="row-link" href={'#' + to}>
      {children}
      <ChevronRight size={17} />
    </a>
  )
}
export const categories = ['Пуля', 'Блиц', 'Рапид', 'Классика', 'Другое']
export function Category({
  value,
  set,
}: {
  value: string
  set: (v: string) => void
}) {
  return (
    <select
      aria-label="Контроль времени"
      value={value}
      onChange={(e) => set(e.target.value)}
    >
      <option value="">Все контроли</option>
      {categories.map((x) => (
        <option key={x}>{x}</option>
      ))}
    </select>
  )
}
