import { useState } from 'react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
} from 'recharts'
import { useData } from '../api/client'
import { Metric, Report } from '../types'
import { Category, Empty, Header, Loading } from '../components/ui'
export function Plot({
  data,
  line = false,
}: {
  data: Metric[]
  line?: boolean
}) {
  const common = (
    <>
      <CartesianGrid vertical={false} stroke="#333b39" strokeDasharray="3 4" />
      <XAxis
        dataKey="name"
        tick={{ fill: '#a5b0ab', fontSize: 11 }}
        tickLine={false}
      />
      <YAxis
        domain={[0, 100]}
        width={32}
        tick={{ fill: '#a5b0ab', fontSize: 11 }}
        tickLine={false}
      />
      <Tooltip
        contentStyle={{ background: '#232a27', borderColor: '#3d4842' }}
        formatter={(v) => [v + '%', 'Точность']}
      />
    </>
  )
  return data.length ? (
    <div style={{ height: 205 }}>
      <ResponsiveContainer width="100%" height="100%">
        {line ? (
          <LineChart data={data}>
            {common}
            <Line dataKey="value" stroke="#a8d986" strokeWidth={3} />
          </LineChart>
        ) : (
          <BarChart data={data}>
            {common}
            <Bar
              dataKey="value"
              fill="#a8d986"
              maxBarSize={40}
              radius={[4, 4, 0, 0]}
            />
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  ) : (
    <Empty title="Нет оценённых ходов" />
  )
}
export default function Analytics() {
  const [cat, setCat] = useState(''),
    { data: d, error } = useData<Report>(
      '/analytics?category=' + encodeURIComponent(cat),
    )
  return (
    <>
      <Header
        title="Аналитика"
        description="Точность, результаты и повторяющиеся решения в вашей игре."
        action={<Category value={cat} set={setCat} />}
      />
      {!d ? (
        <Loading error={error} />
      ) : (
        <>
          <div className="metrics">
            {[
              ['Партий', d.games],
              ['Ходов с оценкой', d.moves],
              [
                'Средняя точность',
                d.accuracy !== null ? d.accuracy + '%' : '—',
              ],
              ['Зевков', d.labels['Зевок'] ?? 0],
            ].map(([k, v]) => (
              <div className="metric" key={k}>
                <small>{k}</small>
                <strong>{v}</strong>
              </div>
            ))}
          </div>
          <div className="columns">
            {[
              ['Фазы партии', d.phase],
              ['Фигуры', d.piece],
              ['Оставшееся время', d.time],
              ['Точность по датам', d.days],
            ].map(([title, values], i) => (
              <section key={String(title)} className="panel">
                <h2>{String(title)}</h2>
                <Plot data={values as Metric[]} line={i === 3} />
              </section>
            ))}
          </div>
          <div className="columns">
            {[
              ['Результаты', d.results],
              ['Качество ходов', d.labels],
              ['Тактические мотивы', d.motifs],
            ].map(([title, values]) => (
              <section className="panel" key={String(title)}>
                <h2>{String(title)}</h2>
                {Object.entries(values).length ? (
                  Object.entries(values).map(([k, v]) => (
                    <div className="stat-line" key={k}>
                      <span>{k}</span>
                      <b>{v}</b>
                    </div>
                  ))
                ) : (
                  <small>Нет данных</small>
                )}
              </section>
            ))}
            <section className="panel">
              <h2>Дебюты</h2>
              {d.openings.map((o) => (
                <div className="stat-line" key={o.name}>
                  <span>
                    {o.name}
                    <small className="block">
                      {Object.entries(o.results)
                        .map(([key, n]) => key + ' ' + n)
                        .join(' · ')}
                    </small>
                  </span>
                  <b>{o.games}</b>
                </div>
              ))}
              {!d.openings.length && <small>Нет партий</small>}
            </section>
          </div>
          {d.critical.length > 0 && (
            <section className="panel">
              <h2>Критические позиции</h2>
              {d.critical.map((m) => (
                <a
                  className="stat-line"
                  key={m.game_id + '-' + m.ply}
                  href={'#game/' + m.game_id + '/' + m.ply}
                >
                  <span>
                    {m.white} — {m.black}
                    <small className="block">
                      {m.label} · {m.san}
                    </small>
                  </span>
                  <b>−{m.loss.toFixed(1)} п.п. ↗</b>
                </a>
              ))}
            </section>
          )}
          <section className="panel">
            <h2>Игровые сессии</h2>
            <p>Новая сессия начинается после перерыва больше часа.</p>
            {d.sessions.map((s) => (
              <div className="stat-line" key={s.start}>
                <span>{s.start} UTC</span>
                <b>
                  Партий: {s.games}
                  {d.personal ? ' · Побед: ' + s.wins : ''}
                </b>
              </div>
            ))}
          </section>
        </>
      )}
    </>
  )
}
