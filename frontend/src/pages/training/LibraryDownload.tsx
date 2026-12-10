import { useEffect, useState } from 'react'
import { Download, Square } from 'lucide-react'
import { api, message, useData } from '../../api/client'
import { Notice } from '../../components/ui'
import { themeLabel } from '../../components/themes'
import { ThemeFilter } from './shared'

interface DownloadJob {
  id: string
  status: string
  processed: number
  inserted: number
  skipped: number
  error: string
  params: { limit: number }
  theme_counts: Record<string, number>
}
interface LibraryStatus {
  counts: Record<string, number>
  puzzle_sources: Record<string, number>
  download: DownloadJob | null
}

export function LibraryDownload() {
  const status = useData<LibraryStatus>('/library/status')
  const [job, setJob] = useState<DownloadJob | null>(null)
  const [min, setMin] = useState(900)
  const [max, setMax] = useState(1750)
  const [limit, setLimit] = useState(60000)
  const [themes, setThemes] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const current = job ?? status.data?.download ?? null
  const active = current && ['pending', 'running', 'cancelling'].includes(current.status)

  useEffect(() => {
    if (!active || !current) return
    const events = new EventSource('/api/library/lichess/progress?job_id=' + current.id)
    const update = (event: MessageEvent) => {
      const next = JSON.parse(event.data) as DownloadJob
      setJob(next)
      if (['complete', 'cancelled', 'failed'].includes(next.status)) {
        events.close()
        status.refresh()
      }
    }
    events.addEventListener('progress', update)
    events.onerror = () => {
      if (events.readyState === EventSource.CLOSED) setNote('Поток прогресса закрыт. Обновите статус библиотеки.')
    }
    return () => {
      events.removeEventListener('progress', update)
      events.close()
    }
  }, [current?.id, active])

  async function start() {
    if (min > max) {
      setNote('Минимальный рейтинг не может быть выше максимального.')
      return
    }
    setBusy(true)
    setNote('')
    try {
      const created = await api<{ id: string }>('/library/lichess/download', 'POST', {
        min_rating: min,
        max_rating: max,
        limit,
        themes,
      })
      setJob({
        id: created.id,
        status: 'pending',
        processed: 0,
        inserted: 0,
        skipped: 0,
        error: '',
        params: { limit },
        theme_counts: {},
      })
    } catch (error) {
      setNote(message(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel form library-download">
      <div className="spread">
        <h2>Библиотека Lichess</h2>
        <small>{status.data?.counts.lib_puzzles ?? '…'} задач</small>
      </div>
      <p>Загрузка в один клик: распаковка и фильтры выполняются потоком, без загрузки всего архива в память.</p>
      <ThemeFilter value={themes} onChange={setThemes} disabled={!!active} />
      <div className="field-pair">
        <label>Рейтинг от<input type="number" value={min} disabled={!!active} onChange={(event) => setMin(Number(event.target.value))} /></label>
        <label>до<input type="number" value={max} disabled={!!active} onChange={(event) => setMax(Number(event.target.value))} /></label>
      </div>
      <label>Лимит задач<input type="number" min={12} step={12} value={limit} disabled={!!active} onChange={(event) => setLimit(Number(event.target.value))} /></label>
      {current ? (
        <div className="download-progress" role="status">
          <div className="spread">
            <strong>{{ pending: 'Подготовка', running: 'Загрузка', cancelling: 'Остановка', complete: 'Загрузка завершена', cancelled: 'Загрузка остановлена', failed: 'Ошибка загрузки' }[current.status] ?? current.status}</strong>
            <span className="mono">{current.inserted}/{current.params.limit}</span>
          </div>
          <progress max={current.params.limit} value={current.inserted} />
          <small>Обработано строк: {current.processed.toLocaleString('ru-RU')} · пропущено: {current.skipped}</small>
          {Object.keys(current.theme_counts).length > 0 && (
            <div className="quota-grid">
              {Object.entries(current.theme_counts).map(([theme, count]) => <span key={theme}>{themeLabel(theme)} <b>{count}</b></span>)}
            </div>
          )}
          {current.error && <Notice text={current.error} />}
        </div>
      ) : <small>Стартовые 300 задач уже доступны без скачивания.</small>}
      <div className="toolbar">
        <button className="primary" disabled={busy || !!active} onClick={start}>
          <Download size={16} /> {current?.status === 'complete' ? 'Новая загрузка' : 'Скачать задачи'}
        </button>
        {active && current.status !== 'cancelling' && (
          <button onClick={async () => {
            try {
              await api('/library/lichess/cancel?job_id=' + current.id, 'POST')
              setJob({ ...current, status: 'cancelling' })
            } catch (error) { setNote(message(error)) }
          }}><Square size={14} /> Остановить</button>
        )}
      </div>
      <Notice text={note} />
    </section>
  )
}
