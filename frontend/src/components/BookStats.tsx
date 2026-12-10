import { useData } from '../api/client'
import type { Side } from '../types'
export function StopRule({ comment }: { comment: string }) {
  const rule = comment.split('[STOP]')[1]?.trim()
  return rule ? (
    <div className="stop-rule">
      <strong>Когда так ходить нельзя</strong>
      <p>{rule}</p>
    </div>
  ) : null
}
export function BookStats({
  fen,
  side,
  comment,
}: {
  fen: string
  side: Side
  comment: string
}) {
  const { data } = useData<{
    games: number
    win_pct: number | null
    draw_pct: number | null
    loss_pct: number | null
    strict_accuracy: number | null
  }>('/repertoire/position?' + new URLSearchParams({ fen, side }))
  return (
    <section className="panel">
      <h2>Моя практика в позиции</h2>
      {data && (
        <p>
          Партий: {data.games} · Победы / ничьи / поражения:{' '}
          {data.win_pct ?? '—'} / {data.draw_pct ?? '—'} /{' '}
          {data.loss_pct ?? '—'}% · Точность: {data.strict_accuracy ?? '—'}%
        </p>
      )}
      <StopRule comment={comment} />
    </section>
  )
}
