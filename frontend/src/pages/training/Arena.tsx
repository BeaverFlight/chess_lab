import { useState } from 'react'
import { api, message, useData } from '../../api/client'
import { Loading, Notice } from '../../components/ui'
type Tabiya = {
  id: number
  category: string
  title: string
  idea_md: string
  stop_rules_json: string
}
type Replay = {
  game_id: number
  side: string
  ply: number
  players: string
  peak_win_pct: number
}

export function Arena() {
  const tabiyas = useData<Tabiya[]>('/training/tabiyas'),
    audit = useData<{ blown_wins: Replay[] }>('/analytics')
  const [elo, level] = useState(1400),
    [busy, working] = useState(false),
    [note, status] = useState('')
  async function open(path: string) {
    working(true)
    try {
      const r = await api<{ id: number }>(path, 'POST')
      location.hash = 'sparring/' + r.id
    } catch (e) {
      status(message(e))
    } finally {
      working(false)
    }
  }
  return (
    <div className="training-workspace">
      <section className="panel form">
        <h2>Дебютные позиции</h2>
        <label>
          Уровень бота
          <select value={elo} onChange={(e) => level(Number(e.target.value))}>
            {[1000, 1200, 1400, 1600, 1800].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>
        {!tabiyas.data && <Loading error={tabiyas.error} />}
        {tabiyas.data?.map((t) => (
          <div key={t.id}>
            <h3>{t.title}</h3>
            <p>{t.idea_md}</p>
            <button
              disabled={busy}
              onClick={() =>
                open('/training/tabiyas/' + t.id + '/prepare?elo=' + elo)
              }
            >
              Сыграть позицию
            </button>
          </div>
        ))}
      </section>
      <aside className="panel">
        <h2>Добивание моих упущенных побед</h2>
        {audit.error && <Loading error={audit.error} />}
        {audit.data?.blown_wins.length === 0 && (
          <p>
            Здесь появятся позиции из разобранных партий профиля, где шанс на
            победу достигал 80%.
          </p>
        )}
        {audit.data?.blown_wins.map((g) => (
          <button
            disabled={busy}
            key={g.game_id}
            onClick={() =>
              open(
                `/sparring/replay?game_id=${g.game_id}&ply=${Math.max(0, g.ply - 1)}&side=${g.side}&elo=${elo}`,
              )
            }
          >
            {g.players} · {g.peak_win_pct}%
          </button>
        ))}
        <Notice text={note} />
      </aside>
    </div>
  )
}
