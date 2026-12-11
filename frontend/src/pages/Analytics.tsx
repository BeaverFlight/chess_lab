import { PieceLabs } from '../components/PositionIntelligence'
import { PreparationReport } from '../components/PreparationReport'
import { useMemo, useState } from 'react'
import { Chess } from 'chess.js'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Line,
  LineChart,
  PolarAngleAxis,
  PolarGrid,
  Pie, PieChart,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts'
import { MessagesSquare, RefreshCw } from 'lucide-react'
import { api, message, useData } from '../api/client'
import { ChessBoard } from '../components/ChessBoard'
import { askCoach, useCoachSources } from '../components/CoachDrawer'
import { Category, Empty, Header, Loading, Notice } from '../components/ui'
import type {
  CompareReport,
  DeepPatterns,
  HeatmapReport,
  Metric,
  OpeningExplorer,
  Overview,
  Report,
  StructureRow,
} from '../types'

const fmt = (value: number | null, suffix = '%') =>
  value === null ? '—' : value + suffix
const chartTooltip = {
  background: '#1e1e24',
  borderColor: '#4a4a5a',
  color: '#e0e0e0',
}
const colorFor = (value: number | null) =>
  value === null ? '#4a4a5a' : value >= 85 ? '#00d9a3' : value >= 70 ? '#ffc107' : '#f44336'

type Example = Report['causes'][number]['examples'][number]

export function MiniBoardPopover({ example }: { example: Example }) {
  const played = example.uci || ''
  const best = example.best || ''
  const marks = [
    ...(played.length >= 4
      ? [{ orig: played.slice(0, 2), dest: played.slice(2, 4), brush: 'red' }]
      : []),
    ...(best.length >= 4
      ? [{ orig: best.slice(0, 2), dest: best.slice(2, 4), brush: 'green' }]
      : []),
  ]
  return (
    <span className="mini-example">
      <a href={'#game/' + example.game_id + '/' + Math.max(0, example.ply - 1)}>
        №{example.game_id} · {example.san}
        <small className="block">Лучший: {example.best_san}</small>
      </a>
      <span className="mini-board-popover" aria-label="Позиция и сравнение ходов">
        <ChessBoard
          fen={example.fen}
          side={example.fen.split(' ')[1] === 'b' ? 'black' : 'white'}
          marks={marks}
        />
        <small>Красная — сыграно · зелёная — лучше</small>
      </span>
    </span>
  )
}

function MetricGrid({ d }: { d: Overview }) {
  const values: [string, string, string?][] = [
    ['Боевая точность', fmt(d.combat_accuracy), 'конкурентные позиции'],
    ['Объективная точность', fmt(d.strict_accuracy), d.moves + ' ходов'],
    ['Чистота добивания', fmt(d.finishing_accuracy), 'перевес от +3'],
    ['Практическая Win%', fmt(d.practical_win_pct), d.games + ' партий'],
    ['ACPL', d.acpl === null ? '—' : String(d.acpl), 'средняя потеря'],
    ['Top-1', fmt(d.top1_rate), 'совпадение с движком'],
    ['Критические ходы', fmt(d.critical_accuracy), 'разрыв ≥ 150 сп'],
    ['Спокойные ходы', fmt(d.calm_accuracy), 'разрыв < 50 сп'],
  ]
  return (
    <div className="metrics analytics-metrics">
      {values.map(([name, value, note]) => (
        <div className="metric" key={name}>
          <small>{name}</small>
          <strong>{value}</strong>
          {note && <small>{note}</small>}
        </div>
      ))}
    </div>
  )
}

export function AccuracyPlot({ data, opponents }: { data: Metric[]; opponents?: number | null }) {
  if (!data.some((item) => item.n)) return <Empty title="Нет оценённых ходов" />
  return (
    <div className="chart-box">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 24, right: 8, left: -18, bottom: 30 }}>
          <CartesianGrid vertical={false} stroke="#35353f" strokeDasharray="3 4" />
          <XAxis
            dataKey="name"
            tick={{ fill: '#9a9aab', fontSize: 10 }}
            tickLine={false}
            angle={-12}
            textAnchor="end"
            tickFormatter={(name, index) => `${name} · n=${data[index]?.n ?? 0}`}
          />
          <YAxis domain={[0, 100]} tick={{ fill: '#9a9aab', fontSize: 11 }} tickLine={false} />
          <Tooltip contentStyle={chartTooltip} />
          {opponents !== null && opponents !== undefined && (
            <ReferenceLine y={opponents} stroke="#9a9aab" strokeDasharray="5 5" label={{ value: 'Соперники', fill: '#9a9aab', fontSize: 10 }} />
          )}
          <Bar dataKey="value" maxBarSize={44} radius={[3, 3, 0, 0]}>
            {data.map((item) => <Cell key={item.name} fill={colorFor(item.value)} />)}
            <LabelList dataKey="value" position="top" fill="#e0e0e0" fontSize={11} formatter={(value: number) => Number(value).toFixed(1)} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

function Examples({ items }: { items: Example[] }) {
  return (
    <div className="example-list">
      {items.map((example) => <MiniBoardPopover example={example} key={example.game_id + '-' + example.ply} />)}
    </div>
  )
}

function MotifGroups({ data, query, onNote }: { data: Report['causes']; query: string; onNote: (text: string) => void }) {
  async function train(theme: string) {
    try {
      const result = await api<{ added: number }>(
        '/puzzles/personal?' + query + '&theme=' + encodeURIComponent(theme),
        'POST',
      )
      onNote('Добавлено задач: ' + result.added)
    } catch (error) {
      onNote(message(error))
    }
  }
  if (!data.length) return <Empty title="Подтверждённых мотивов нет" />
  return (
    <div className="motif-list">
      {data.map((cause) => (
        <article className="data-row" key={cause.kind + cause.theme}>
          <div className="grow">
            <h3>{cause.theme}</h3>
            <p>{cause.count} случаев · −{cause.avg_win_loss ?? '—'} п.п. в среднем · {cause.average_loss} сп</p>
            <Examples items={cause.examples} />
          </div>
          <div className="row-actions">
            <button onClick={() => void train(cause.theme)}>Создать тренировку</button>
            <button onClick={() => askCoach({ label: cause.theme, url: '/coach/context/analytics?' + query + '&theme=' + encodeURIComponent(cause.theme), preset: 'training' })}>
              Разобрать с ИИ
            </button>
          </div>
        </article>
      ))}
    </div>
  )
}

function OverviewTab({ d, query }: { d: Overview; query: string }) {
  const [note, setNote] = useState('')
  return (
    <>
      <MetricGrid d={d} />
      <div className="analytics-layout overview-grid">
        <section className="panel radar-panel">
          <div className="spread"><h2>Радар игрока и соперников</h2><small>8 осей · Edge {fmt(d.accuracy_edge, ' п.п.')}</small></div>
          <div className="radar-box">
            <ResponsiveContainer width="100%" height="100%">
              <RadarChart data={d.radar} outerRadius="72%">
                <PolarGrid stroke="#4a4a5a" />
                <PolarAngleAxis dataKey="axis" tick={{ fill: '#b7b7c2', fontSize: 11 }} />
                <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
                <Radar name="Вы" dataKey="user" stroke="#00d9a3" fill="#00d9a3" fillOpacity={0.22} />
                <Radar name="Соперники" dataKey="opponents" stroke="#9a9aab" fill="#9a9aab" fillOpacity={0.08} strokeDasharray="5 4" />
                <Tooltip contentStyle={chartTooltip} />
              </RadarChart>
            </ResponsiveContainer>
          </div>
          <div className="legend"><span className="mint">Вы</span><span>Пунктир — соперники</span><span>Практическая точность: {fmt(d.practical_accuracy)}</span></div>
        </section>
        <section className="panel">
          <div className="spread"><h2>Три рычага роста</h2><small>count × Win% loss</small></div>
          <MotifGroups data={d.growth_levers} query={query} onNote={setNote} />
          <Notice text={note} />
        </section>
      </div>
    </>
  )
}

function Heatmap({ data }: { data: HeatmapReport }) {
  const [selected, setSelected] = useState('')
  const cells = new Map(data.cells.map((cell) => [cell.square, cell]))
  const current = cells.get(selected)
  const squares = []
  for (let rank = 8; rank >= 1; rank--)
    for (const file of 'abcdefgh') squares.push(file + rank)
  return (
    <div className="heatmap-layout">
      <div className="heatmap" aria-label="Тепловая карта 8 на 8">
        {squares.map((square) => {
          const cell = cells.get(square)!
          const intensity = Math.min(0.88, 0.12 + cell.count * 0.14)
          return (
            <button
              key={square}
              className={selected === square ? 'selected' : ''}
              style={{ background: cell.count ? `rgba(244, 67, 54, ${intensity})` : '#202027' }}
              onClick={() => setSelected(square)}
              title={square + ': ' + cell.count + ' случаев'}
            >
              <small>{square}</small><b>{cell.count || ''}</b>
            </button>
          )
        })}
      </div>
      <div className="heatmap-detail">
        {current ? (
          <><h3>{current.square} · {current.count} случаев</h3><p>Точность {fmt(current.avg_accuracy)} · средняя потеря {current.avg_cpl_loss ?? '—'} сп</p><Examples items={current.examples} /></>
        ) : <p>Выберите клетку, чтобы увидеть позиции и лучшие ходы.</p>}
      </div>
    </div>
  )
}

function LossChart({data}:{data:DeepPatterns}) {
  const colors=['#e28c78','#eab85c','#9a87cd','#6dabc3','#8bb084','#b8869c','#888']
  const groups=Object.entries(data.loss_autopsy).map(([key,count])=>({key,name:autopsyNames[key] || key,count}))
  const n=groups.reduce((sum,g)=>sum+g.count,0)
  return <section className="panel"><h2>Аутопсия поражений · n={n}</h2>{n ? <>
    <ResponsiveContainer width="100%" height={200}><PieChart><Pie data={groups} nameKey="name" dataKey="count" innerRadius={42} outerRadius={75} label={({value})=>value}>
      {groups.map((g,i)=><Cell key={g.key} fill={colors[i % colors.length]} />)}</Pie><Tooltip /></PieChart></ResponsiveContainer>
    {groups.map(g=><div key={g.key}><strong>{g.name} · {g.count} ({Math.round(100*g.count/n)}%)</strong><p>{data.autopsy_examples[g.key]?.map(id=><a key={id} href={'#game/'+id}>Партия №{id}　</a>)}</p></div>)}</> :
    <Empty title="Поражений с анализом нет" />}</section>
}

const autopsyNames: Record<string, string> = {
  opening_collapse: 'Дебютный провал', time_loss: 'Цейтнот', blown_win: 'Упущенная победа',
  unclassified: 'Без однозначного диагноза', early_resign: 'Ранняя сдача', single_blunder: 'Одиночный зевок', positional_outplay: 'Позиционное переигрывание',
}

function ErrorsTab({ query }: { query: string }) {
  const [mode, setMode] = useState('blunders')
  const [side, setSide] = useState('white')
  const [note, setNote] = useState('')
  const filterQuery = new URLSearchParams(query)
  filterQuery.delete('side')
  const deep = useData<DeepPatterns>('/analytics/deep-patterns?' + query)
  const heat = useData<HeatmapReport>(`/analytics/heatmaps?mode=${mode}&side=${side}&${filterQuery}`)
  return (
    <>
      <div className="analytics-layout">
        <section className="panel"><h2>Допущенные ошибки</h2>{deep.data ? <MotifGroups data={deep.data.allowed_motifs} query={query} onNote={setNote} /> : <Loading error={deep.error} />}</section>
        <section className="panel"><h2>Упущенные возможности</h2>{deep.data ? <MotifGroups data={deep.data.missed_motifs} query={query} onNote={setNote} /> : <Loading error={deep.error} />}</section>
      </div>
      <Notice text={note} />
      <section className="panel">
        <div className="spread"><h2>Тепловая карта решений</h2><div className="toolbar"><select aria-label="Режим карты" value={mode} onChange={(e) => setMode(e.target.value)}><option value="blunders">Зевки</option><option value="bishop">Слон</option><option value="knight">Конь</option></select><select aria-label="Сторона карты" value={side} onChange={(e) => setSide(e.target.value)}><option value="white">Белые</option><option value="black">Чёрные</option></select></div></div>
        {heat.data ? <Heatmap data={heat.data} /> : <Loading error={heat.error} />}
      </section>
      {deep.data && <LossChart data={deep.data} />}
    </>
  )
}

function Openings({ query }: { query: string }) {
  const [side, setSide] = useState<'white' | 'black'>('white')
  const [fen, setFen] = useState(new Chess().fen())
  const filterQuery = new URLSearchParams(query)
  filterQuery.delete('side')
  const explorer = useData<OpeningExplorer>(`/analytics/opening-explorer?side=${side}&fen=${encodeURIComponent(fen)}&${filterQuery}`)
  const structures = useData<StructureRow[]>('/analytics/structures?' + query)
  function play(uci: string) {
    const game = new Chess(fen)
    game.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
    setFen(game.fen())
  }
  return (
    <>
      <section className="panel">
        <div className="spread"><h2>Дерево реальных партий</h2><div className="toolbar"><select aria-label="Сторона репертуара" value={side} onChange={(e) => { setSide(e.target.value as 'white' | 'black'); setFen(new Chess().fen()) }}><option value="white">За белых</option><option value="black">За чёрных</option></select><button onClick={() => setFen(new Chess().fen())}>В начало</button></div></div>
        <div className="table-scroll"><table className="data-table"><thead><tr><th>Ход</th><th>Партии</th><th>В / Н / П</th><th>Оценка</th><th>Боевая</th><th>Объективная</th></tr></thead><tbody>{explorer.data?.moves.map((move) => <tr key={move.uci}><td><button className="table-move" onClick={() => play(move.uci)}>{move.san}</button></td><td>{move.games}</td><td>{move.win} / {move.draw} / {move.loss}</td><td>{move.avg_eval_move10 ?? '—'}</td><td>{fmt(move.competitive_acc)}</td><td>{fmt(move.strict_acc)}</td></tr>)}</tbody></table></div>
        {explorer.data && !explorer.data.moves.length && <Empty title="Из этой позиции партий нет"><button onClick={() => setFen(new Chess().fen())}>Вернуться к начальной</button></Empty>}
        {!explorer.data && <Loading error={explorer.error} />}
      </section>
      <section className="panel"><h2>Пешечные структуры</h2><div className="table-scroll"><table className="data-table"><thead><tr><th>Структура</th><th>Партии</th><th>Счёт</th><th>Точность</th><th>Зевки / партию</th></tr></thead><tbody>{structures.data?.map((row) => <tr key={row.name}><td>{row.name}</td><td>{row.games}</td><td>{fmt(row.score_pct)}</td><td>{fmt(row.strict_acc)}</td><td>{row.blunders_per_game}</td></tr>)}</tbody></table></div>{structures.data && !structures.data.length && <Empty title="Нет партий в выборке" />}{!structures.data && <Loading error={structures.error} />}</section>
    </>
  )
}

function ProgressTab({ query }: { query: string }) {
  const [a, setA] = useState('90')
  const [b, setB] = useState('30')
  const compare = useData<CompareReport>(`/analytics/compare?window_a=${a}&window_b=${b}&${query}`)
  const deep = useData<DeepPatterns>('/analytics/deep-patterns?' + query)
  const base = useData<Overview>('/analytics/overview?' + query)
  return (
    <>
      <section className="panel"><div className="spread"><h2>До / После</h2><div className="toolbar"><select aria-label="Первый период" value={a} onChange={(e) => setA(e.target.value)}><option value="90">90 дней</option><option value="30">30 дней</option><option value="7">7 дней</option><option value="all">Всё время</option></select><select aria-label="Второй период" value={b} onChange={(e) => setB(e.target.value)}><option value="30">30 дней</option><option value="7">7 дней</option><option value="90">90 дней</option><option value="all">Всё время</option></select></div></div>
        {compare.data ? <><Notice text={compare.data.small_sample ? `Малая выборка: ${compare.data.games_a} и ${compare.data.games_b} партий. Дельты ориентировочные.` : null} /><div className="table-scroll"><table className="data-table"><thead><tr><th>Метрика</th><th>До</th><th>После</th><th>Изменение</th></tr></thead><tbody>{compare.data.metrics.map((row) => <tr key={row.field}><td>{row.label}</td><td>{row.a ?? '—'}</td><td>{row.b ?? '—'}</td><td className={row.delta !== null && row.delta >= 0 ? 'mint' : 'negative'}>{row.delta === null ? '—' : (row.delta >= 0 ? '+' : '') + row.delta}</td></tr>)}</tbody></table></div></> : <Loading error={compare.error} />}
      </section>
      {deep.data && <><div className="analytics-layout"><section className="panel"><h2>Выносливость по ходам</h2><AccuracyPlot data={deep.data.stamina_curve} opponents={base.data?.opp_accuracy} /></section><section className="panel"><h2>Скользящий тренд · 20 партий</h2><div className="chart-box"><ResponsiveContainer width="100%" height="100%"><LineChart data={deep.data.rolling_trend}><CartesianGrid stroke="#35353f" strokeDasharray="3 4" /><XAxis dataKey="played" tick={{ fill: '#9a9aab', fontSize: 10 }} /><YAxis domain={[0, 100]} tick={{ fill: '#9a9aab' }} /><Tooltip contentStyle={chartTooltip} /><Line dataKey="value" stroke="#00d9a3" dot={false} strokeWidth={2} /></LineChart></ResponsiveContainer></div></section></div>
      <section className="panel"><h2>Время и цена решения</h2><div className="scatter-box"><ResponsiveContainer width="100%" height="100%"><ScatterChart><CartesianGrid stroke="#35353f" strokeDasharray="3 4" /><XAxis type="number" dataKey="spent_sec" name="Секунд" tick={{ fill: '#9a9aab' }} /><YAxis type="number" dataKey="cpl_loss" name="Потеря" tick={{ fill: '#9a9aab' }} /><ZAxis range={[55, 150]} /><Tooltip contentStyle={chartTooltip} cursor={{ strokeDasharray: '3 3' }} /><Scatter data={deep.data.time_scatter} fill="#ffc107" /></ScatterChart></ResponsiveContainer></div></section>
      <div className="analytics-layout"><section className="panel"><h2>Безопасность короля</h2>{deep.data.king_safety.map((row) => <div className="stat-line" key={row.castling_type + row.opposite_castling}><span>{row.castling_type === 'short' ? 'Короткая' : row.castling_type === 'long' ? 'Длинная' : 'Без рокировки'}{row.opposite_castling ? ' · разные фланги' : ''}<small className="block">{row.games} партий</small></span><b>{fmt(row.strict_acc)}</b></div>)}</section><section className="panel"><h2>Сила соперников</h2>{deep.data.opponent_groups.map((row) => <div className="stat-line" key={row.name}><span>{row.name}<small className="block">{row.games} партий · счёт {row.score_pct}%</small></span><b>{fmt(row.strict_acc)}</b></div>)}</section></div></>}
    </>
  )
}

const tabs = [
  ['overview', 'Обзор и Радар'],
  ['preparation', 'Моя подготовка'],
  ['errors', 'Ошибки и Тепловые карты'],
  ['openings', 'Дебюты и Структуры'],
  ['progress', 'Время, Сессии и Прогресс'],
  ['piece-labs', 'Лаборатории фигур'],
]

export default function Analytics() {
  const [tab, setTab] = useState('overview')
  const [cat, setCat] = useState(''), [side, setSide] = useState(''), [rated, setRated] = useState(true)
  const [min, setMin] = useState('8'), [n, setN] = useState(''), [days, setDays] = useState('0')
  const [busy, setBusy] = useState(false), [note, setNote] = useState('')
  const query = useMemo(() => new URLSearchParams({ category: cat, side, rated_only: String(rated), min_moves: min || '0', days, ...(n ? { last_n: n } : {}) }).toString(), [cat, side, rated, min, n, days])
  const context = { label: 'Текущий срез аналитики', url: '/coach/context/analytics?' + query, preset: 'training' }
  useCoachSources([context])
  const overview = useData<Overview>('/analytics/overview?' + query)
  async function recompute() {
    setBusy(true); setNote('')
    try {
      const result = await api<{ games: number; reviews: number }>('/analytics/recompute', 'POST', {})
      setNote(`Пересчитано: ${result.reviews} ходов в ${result.games} партиях. Заметки и аннотации сохранены.`)
      window.dispatchEvent(new Event('coach-applied'))
    } catch (error) { setNote(message(error)) } finally { setBusy(false) }
  }
  return (
    <>
      <Header title="Аналитика" description="Критические решения, структуры и повторяющиеся причины потерь." action={<Category value={cat} set={setCat} />} />
      <section className="panel toolbar analytics-filters">
        <button disabled={busy} onClick={() => void recompute()}><RefreshCw size={15} />{busy ? 'Пересчёт…' : 'Обновить аналитику'}</button>
        <button onClick={() => askCoach(context)}><MessagesSquare size={15} />Обсудить этот срез с ИИ</button>
        <label>Сторона <select value={side} onChange={(e) => setSide(e.target.value)}><option value="">Обе</option><option value="white">Белые</option><option value="black">Чёрные</option></select></label>
        <label className="check-label"><input type="checkbox" checked={rated} onChange={(e) => setRated(e.target.checked)} /> Рейтинговые</label>
        <label>Мин. ходов <input type="number" min="0" value={min} onChange={(e) => setMin(e.target.value)} /></label>
        <label>Последние N <input type="number" min="1" value={n} onChange={(e) => setN(e.target.value)} /></label>
        <label>Период <select value={days} onChange={(e) => setDays(e.target.value)}>{[0, 7, 30, 90].map((value) => <option key={value} value={value}>{value ? value + ' дней' : 'Всё время'}</option>)}</select></label>
      </section>
      <Notice text={note} />
      <nav className="analytics-tabs" aria-label="Разделы аналитики">{tabs.map(([id, label]) => <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}</nav>
      {tab === 'overview' && (overview.data ? <OverviewTab d={overview.data} query={query} /> : <Loading error={overview.error} />)}
      {tab === 'preparation' && <PreparationReport key={query} query={query} />}
      {tab === 'errors' && <ErrorsTab query={query} />}
      {tab === 'openings' && <Openings query={query} />}
      {tab === 'progress' && <ProgressTab query={query} />}
      {tab === 'piece-labs' && <PieceLabs query={query} />}
    </>
  )
}
