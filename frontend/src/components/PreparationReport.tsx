import { useState } from 'react'
import { useData } from '../api/client'
import { Loading } from './ui'
import { askCoach } from './CoachDrawer'
import { CalculationJournal } from './CalculationJournal'

interface Position {
  game_id: number
  ply: number
  san: string
  players: string
  played: string
}
interface Rate {
  n: number
  successes: number
  games: number
  pct: number | null
  successful_examples: Position[]
  examples: Position[]
}
interface Metric {
  key: string
  title: string
  definition: string
  current: Rate
  previous: Rate
  delta: number | null
}
const reasons: Record<string, string> = {
  own: 'Ваше отклонение',
  opponent: 'Отклонение соперника',
  end: 'Конец записанной ветки',
  inside: 'До конца по книге',
  outside: 'Вне репертуара',
}
interface Opening {
  opening: string
  side: string
  games: number
  exits: Record<string, number>
  delta_cp: number | null
  n: number
  examples: (Position & {
    reason: string
    delta_cp: number | null
    expected: string[]
  })[]
}
interface Report {
  needs_side: boolean
  games: number
  journal_counts: Partial<
    Record<
      | 'total'
      | 'considered'
      | 'replies'
      | 'correct_replies'
      | 'correct_estimates',
      number
    >
  >
  coverage: number
  sessions: { category: string; metrics: Metric[] }[]
  openings: Opening[]
  queue: Position[]
  history: Position[]
}
const signed = (n: number) => (n > 0 ? '+' : '') + n.toLocaleString('ru-RU')
function frequency(rate: Rate) {
  return rate.n
    ? rate.successes +
        '/' +
        rate.n +
        ' · ' +
        rate.pct?.toLocaleString('ru-RU') +
        '%'
    : 'Нет позиций'
}
function GameLink({ ex }: { ex: Position }) {
  return (
    <a href={'#game/' + ex.game_id + '/' + (ex.ply - 1)}>
      {ex.players} · полуход {ex.ply} ({ex.san})
    </a>
  )
}
export function PreparationReport({ query }: { query: string }) {
  const [windowSize, windowChanged] = useState(10),
    [active, review] = useState<Position>()
  const [opening, selectOpening] = useState('')
  const params = query + '&window=' + windowSize
  const report = useData<Report>('/analytics/preparation?' + params),
    data = report.data
  if (active)
    return (
      <CalculationJournal
        gameId={active.game_id}
        ply={active.ply}
        close={() => {
          review(undefined)
          report.refresh()
        }}
      />
    )
  if (!data) return <Loading error={report.error} />
  if (data.needs_side)
    return (
      <section className="panel">
        <h2>Чьи решения сравнивать?</h2>
        <p>
          Укажите игровое имя в <a href="#settings">настройках</a> или выберите
          сторону над вкладками. По цвету можно исследовать и партии из книги.
        </p>
      </section>
    )
  if (!data.games)
    return (
      <section className="panel">
        <h2>В этой выборке нет партий</h2>
        <p>
          Измените фильтры или <a href="#import">импортируйте PGN</a>.
        </p>
      </section>
    )
  return (
    <div className="stack">
      <section className="panel form">
        <div className="spread">
          <h2>Решения в реальной игре</h2>
          <button
            onClick={() =>
              askCoach({
                label: 'Подготовка по моим партиям',
                url: '/coach/context/preparation?' + params,
                preset: 'training',
              })
            }
          >
            Обсудить с ИИ
          </button>
        </div>
        <label>
          Размер одного окна
          <select
            value={windowSize}
            onChange={(e) => windowChanged(Number(e.target.value))}
          >
            {[5, 10, 20].map((n) => (
              <option key={n} value={n}>
                {n} разобранных партий
              </option>
            ))}
          </select>
        </label>
        <p>
          Для каждого контроля последние партии сравниваются с непосредственно
          предшествующими. Дробь показывает успешные решения среди подходящих
          позиций.
        </p>
        {!data.sessions.length && (
          <p>
            Для сравнения нужен анализ партий движком.{' '}
            <a href="#dashboard">Открыть очередь анализа</a>
          </p>
        )}
        {data.sessions.map((s) => (
          <div key={s.category}>
            <h3>
              {s.category} · {s.metrics[0].current.games} партий сейчас /{' '}
              {s.metrics[0].previous.games} ранее
            </h3>
            <div className="prep-table">
              <table>
                <thead>
                  <tr>
                    <th>Навык</th>
                    <th>Сейчас</th>
                    <th>Ранее</th>
                    <th>Изменение</th>
                  </tr>
                </thead>
                <tbody>
                  {s.metrics.map((m) => (
                    <tr key={m.key}>
                      <td>
                        <strong>{m.title}</strong>
                        <small>{m.definition}</small>
                        {(
                          [
                            ['Примеры потерь', m.current.examples],
                            ['Удачные решения', m.current.successful_examples],
                          ] as const
                        ).map(
                          ([title, positions]) =>
                            positions.length > 0 && (
                              <details key={title}>
                                <summary>{title}</summary>
                                {positions.map((x) => (
                                  <p key={x.game_id + '-' + x.ply}>
                                    <GameLink ex={x} />
                                  </p>
                                ))}
                              </details>
                            ),
                        )}
                      </td>
                      <td>{frequency(m.current)}</td>
                      <td>{frequency(m.previous)}</td>
                      <td>
                        {m.delta !== null ? signed(m.delta) + ' п. п.' : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))}
      </section>
      <section className="panel form">
        <h2>Где заканчивается дебютная подготовка</h2>
        <p>
          В {data.coverage} из {data.games} партий встретилась позиция из
          текущего репертуара за сыгранный цвет. Среднее изменение оценки
          считается от позиции перед выходом до позиции через три полных хода, с
          точки зрения игрока.
        </p>
        {data.coverage === 0 && (
          <a href="#repertoire">Открыть репертуар и добавить свою ветку →</a>
        )}
        <label>
          Найти дебют
          <input
            value={opening}
            placeholder="Например, Сицилианская"
            onChange={(e) => selectOpening(e.target.value)}
          />
        </label>
        {data.openings
          .filter((o) =>
            o.opening.toLowerCase().includes(opening.toLowerCase()),
          )
          .map((o) => (
            <details key={o.side + o.opening}>
              <summary>
                {o.opening} · {o.side === 'white' ? 'Белые' : 'Чёрные'} ·{' '}
                {o.games} партий
              </summary>
              <p>
                {Object.entries(o.exits)
                  .map(([k, v]) => reasons[k] + ' · ' + v)
                  .join(' / ')}
              </p>
              <p>
                {o.delta_cp === null
                  ? 'Для сравнения оценок данных пока нет.'
                  : 'Среднее изменение ' +
                    signed(o.delta_cp) +
                    ' cp · n=' +
                    o.n}
              </p>
              {o.examples.map((x) => (
                <p key={x.game_id}>
                  {reasons[x.reason]} · <GameLink ex={x} />
                  {x.expected.length > 0 &&
                    ' · в репертуаре: ' + x.expected.join(', ')}
                  {x.delta_cp !== null && ' · ' + signed(x.delta_cp) + ' cp'}
                </p>
              ))}
            </details>
          ))}
      </section>
      <section className="panel form">
        <h2>Журнал расчёта</h2>
        <p>
          Вернитесь к критической позиции из своей партии. Запишите
          ход-кандидат, возможный ответ и свою оценку до просмотра линии
          Stockfish.
        </p>
        {data.queue.length > 0 ? (
          <>
            <button className="primary" onClick={() => review(data.queue[0])}>
              Разобрать позицию вслепую
            </button>
            <details>
              <summary>Выбрать партию · {data.queue.length}</summary>
              {data.queue.map((x) => (
                <p key={x.game_id}>
                  <button onClick={() => review(x)}>
                    {x.players} · {x.played} · полуход {x.ply}
                  </button>
                </p>
              ))}
            </details>
          </>
        ) : (
          <small>
            Новых критических позиций в разобранных партиях выборки пока нет.
          </small>
        )}
        {!!data.journal_counts.total && (
          <div className="notice">
            <strong>
              Что показывает журнал · n={data.journal_counts.total}
            </strong>
            <p>
              Ход движка среди кандидатов ·{' '}
              {data.journal_counts.considered || 0}/{data.journal_counts.total}.
              Совпала оценка позиции ·{' '}
              {data.journal_counts.correct_estimates || 0}/
              {data.journal_counts.total}.
            </p>
            <p>
              Предсказан ответ соперника ·{' '}
              {data.journal_counts.correct_replies || 0}/
              {data.journal_counts.replies || 0} позиций с сохранённым ответом.
            </p>
          </div>
        )}
        {data.history.length > 0 && (
          <>
            <h3>Последние записи</h3>
            {data.history.map((x) => (
              <button key={x.game_id + '-' + x.ply} onClick={() => review(x)}>
                {x.players} · полуход {x.ply}
              </button>
            ))}
          </>
        )}
      </section>
    </div>
  )
}
