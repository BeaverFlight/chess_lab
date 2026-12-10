import { askCoach } from './CoachDrawer'
import { useState } from 'react'
import { ScoreGrid } from './ScoreGrid'
import { api, message } from '../api/client'
import type { Report } from '../types'
import { Notice } from './ui'
export function Audit({ d, query }: { d: Report; query: string }) {
  const [note, setNote] = useState('')
  return (
    <>
      <div className="columns">
        <ScoreGrid title="Точность игрока" scores={d} />
        <section className="panel">
          <h2>Сравнение с соперниками</h2>
          <p>
            Объективная точность соперников: {d.opp_accuracy ?? '—'}% · Разница:{' '}
            {d.accuracy_edge ?? '—'} п.п.
          </p>
          {d.streaks.map((s) => (
            <p key={s.name}>
              {s.name}: {s.win_rate ?? '—'}% побед · {s.n} партий
            </p>
          ))}
        </section>
      </div>
      <section className="panel">
        <h2>Почему я ошибаюсь?</h2>
        {!d.causes.length && (
          <small>Нет подтверждённых причин в выборке.</small>
        )}
        {d.causes.map((c) => (
          <article key={c.kind + c.theme} className="assignment">
            <h3>{c.theme}</h3>
            <button
              onClick={() =>
                askCoach({
                  label: c.theme,
                  url:
                    '/coach/context/analytics?' +
                    query +
                    '&theme=' +
                    encodeURIComponent(c.theme),
                  preset: 'training',
                })
              }
            >
              Разобрать причину с ИИ
            </button>
            <p>
              {c.count} случаев · средняя потеря {c.average_loss} сп
            </p>
            <div className="toolbar">
              {c.examples.map((e) => (
                <a
                  className="sub-link"
                  href={'#game/' + e.game_id + '/' + (e.ply - 1)}
                  key={e.game_id}
                >
                  №{e.game_id} · {e.san} ↗
                </a>
              ))}
              <button
                onClick={async () => {
                  try {
                    const r = await api<{ added: number }>(
                      '/puzzles/personal?' +
                        query +
                        '&theme=' +
                        encodeURIComponent(c.theme),
                      'POST',
                    )
                    setNote('Добавлено задач: ' + r.added)
                  } catch (e) {
                    setNote(message(e))
                  }
                }}
              >
                Собрать тренировку
              </button>
            </div>
          </article>
        ))}
        <Notice text={note} />
      </section>
      <div className="columns">
        {[
          ['Время на ход', d.spent],
          ['Номер партии в сессии', d.session_position],
        ].map(([title, values]) => (
          <section className="panel" key={String(title)}>
            <h2>{String(title)}</h2>
            {(values as Report['spent']).map((v) => (
              <p key={v.name}>
                {v.name} · {v.n} ходов · {v.value}% точности · {v.blunder_rate}%
                зевков
              </p>
            ))}
          </section>
        ))}
      </div>
      <section className="panel">
        <h2>Добровольные размены</h2>
        <p>
          Плохих разменов: {d.bad_exchanges.count} · средняя потеря{' '}
          {d.bad_exchanges.average_loss ?? '—'} сп
        </p>
        {d.bad_exchanges.examples.map((e) => (
          <a
            className="row-link"
            key={e.game_id}
            href={'#game/' + e.game_id + '/' + e.ply}
          >
            №{e.game_id} · {e.san} · {e.cpl_loss} сп
          </a>
        ))}
      </section>
      <section className="panel">
        <h2>Упущенные победы</h2>
        {d.blown_wins.map((g) => (
          <a
            className="row-link"
            key={g.game_id}
            href={'#game/' + g.game_id + '/' + (g.ply - 1)}
          >
            {g.players} · пик {g.peak_win_pct}% ·{' '}
            {g.ended_with_advantage
              ? 'перевес до конца записи'
              : 'потеря на полуходе ' + g.ply}{' '}
            ↗
          </a>
        ))}
      </section>
    </>
  )
}
