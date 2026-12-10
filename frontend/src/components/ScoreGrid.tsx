import type { Scores } from '../types'
export function ScoreGrid({
  scores,
  title,
}: {
  scores: Scores
  title: string
}) {
  const labels: Record<keyof Scores, string> = {
    combat_accuracy: 'Боевая точность',
    strict_accuracy: 'Объективная точность',
    finishing_accuracy: 'Чистота добивания',
    practical_accuracy: 'Практическая точность (Win%)',
    acpl: 'Средняя потеря (ACPL)',
    top1_rate: 'Top-1 с допуском 10 сп',
  }
  return (
    <section className="panel">
      <h2>{title}</h2>
      {(Object.keys(labels) as (keyof Scores)[]).map((k) => (
        <div className="stat-line" key={k}>
          <span>{labels[k]}</span>
          <b>
            {scores[k] != null
              ? scores[k]?.toFixed(1) + (k === 'acpl' ? ' сп' : '%')
              : '—'}
          </b>
        </div>
      ))}
    </section>
  )
}
