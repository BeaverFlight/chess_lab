import { useEffect, useState } from 'react'
import { Plus } from 'lucide-react'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, message, useData } from '../../api/client'
import { Notice } from '../../components/ui'
import { Tactics } from './Tactics'
import { ThemeFilter, seconds } from './shared'

interface WoodSet {
  id: number
  name: string
  size: number
  round: number
  cursor: number
  last_seconds: number | null
}
interface WoodRun {
  round: number
  seconds: number
  accuracy: number
  correct: number
  attempts: number
}

function RunsChart({ setId }: { setId: number }) {
  const runs = useData<WoodRun[]>(`/training/woodpecker/sets/${setId}/runs`)
  if (!runs.data?.length) return <div className="panel"><h2>Прогресс по кругам</h2><p>Завершите первый круг — здесь появятся время и точность.</p></div>
  return (
    <section className="panel">
      <h2>Прогресс по кругам</h2>
      <div className="chart-box wood-chart">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={runs.data} margin={{ top: 12, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="#313934" strokeDasharray="3 3" />
            <XAxis dataKey="round" tickFormatter={(value) => `Круг ${value}`} stroke="#a1ada5" />
            <YAxis yAxisId="time" stroke="#a1ada5" tickFormatter={seconds} />
            <YAxis yAxisId="accuracy" orientation="right" domain={[0, 100]} unit="%" stroke="#b4df95" />
            <Tooltip formatter={(value, name) => name === 'Точность' ? `${value}%` : seconds(Number(value))} labelFormatter={(value) => `Круг ${value}`} />
            <Legend />
            <Line yAxisId="time" type="monotone" dataKey="seconds" name="Время" stroke="#a1ada5" strokeWidth={2} dot />
            <Line yAxisId="accuracy" type="monotone" dataKey="accuracy" name="Точность" stroke="#b4df95" strokeWidth={2} dot />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </section>
  )
}

export function Woodpecker() {
  const sets = useData<WoodSet[]>('/training/woodpecker/sets')
  const [selected, setSelected] = useState<number | null>(null)
  const [name, setName] = useState('Точность 30')
  const [size, setSize] = useState(30)
  const [personal, setPersonal] = useState(0)
  const [themes, setThemes] = useState<string[]>([])
  const [min, setMin] = useState(900)
  const [max, setMax] = useState(1750)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    if (!selected && sets.data?.length) setSelected(sets.data[0].id)
  }, [sets.data, selected])

  async function create() {
    if (!name.trim()) return
    if (min > max) {
      setNote('Минимальный рейтинг выше максимального.')
      return
    }
    setBusy(true)
    try {
      const created = await api<{ id: number }>('/training/woodpecker/sets', 'POST', {
        name: name.trim(), size, themes, min_rating: min, max_rating: max, personal_percent: personal,
      })
      sets.refresh()
      setSelected(created.id)
      setNote('Набор зафиксирован. Повторяйте одни и те же позиции от круга к кругу.')
    } catch (error) {
      setNote(message(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="panel woodpecker-config">
        <div className="woodpecker-current">
          <label>Текущий набор
            <select value={selected ?? ''} onChange={(event) => setSelected(Number(event.target.value) || null)}>
              <option value="">Выберите набор</option>
              {sets.data?.map((set) => <option key={set.id} value={set.id}>{set.name} · круг {set.round} · {set.cursor}/{set.size}</option>)}
            </select>
          </label>
          {selected && sets.data?.find((set) => set.id === selected)?.last_seconds != null && <small>Прошлый круг: {seconds(sets.data.find((set) => set.id === selected)!.last_seconds!)}</small>}
        </div>
        <details className="woodpecker-new">
          <summary><Plus size={16} /> Новый набор</summary>
          <div className="woodpecker-form">
            <label>Название<input value={name} maxLength={180} onChange={(event) => setName(event.target.value)} /></label>
            <label>Размер · {size}<input type="range" min={30} max={100} step={5} value={size} onChange={(event) => setSize(Number(event.target.value))} /></label>
            <label>Личных ошибок · {personal}%<input type="range" min={0} max={100} step={10} value={personal} onChange={(event) => setPersonal(Number(event.target.value))} /></label>
            <ThemeFilter value={themes} onChange={setThemes} />
            <div className="field-pair">
              <label>Рейтинг от<input type="number" value={min} onChange={(event) => setMin(Number(event.target.value))} /></label>
              <label>до<input type="number" value={max} onChange={(event) => setMax(Number(event.target.value))} /></label>
            </div>
            <button className="primary" disabled={busy || !name.trim()} onClick={create}>Создать набор</button>
          </div>
        </details>
      </section>
      <Notice text={note || sets.error} />
      {selected ? (
        <>
          <Tactics key={selected} setId={selected} onRoundComplete={() => { sets.refresh(); setRevision((value) => value + 1) }} />
          <RunsChart key={`${selected}-${revision}`} setId={selected} />
        </>
      ) : (
        <div className="panel empty"><strong>Создайте первый набор из 30–100 задач</strong><span>В нём может быть от 0 до 100% ошибок из ваших разобранных партий.</span></div>
      )}
    </>
  )
}
