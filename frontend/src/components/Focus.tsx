import { useData } from '../api/client'
export function Focus() {
  const { data } = useData<{
    title: string
    rules_before_move: string[]
    recommended_themes: string[]
  } | null>('/coach/focus')
  if (!data) return null
  return (
    <section className="panel">
      <h2>Фокус недели · {data.title}</h2>
      {data.rules_before_move.map((r, i) => (
        <p key={i}>{r}</p>
      ))}
      <small>{data.recommended_themes.join(' · ')}</small>
    </section>
  )
}
