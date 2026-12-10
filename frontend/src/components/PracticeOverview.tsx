import { useEffect } from 'react'
import { useData } from '../api/client'
import { Batch } from './Batch'
import { askCoach, auditSource } from './CoachDrawer'
import type { Playlist } from '../pages/Daily'
import { Loading } from './ui'

export function PracticeOverview() {
  const plan = useData<Playlist>('/training/daily-playlist')
  const skills = useData<{
    games: number
    reviewed: number
    branches: [string, number, number][]
  }>('/training/skills')
  const library = useData<{
    counts: { lib_puzzles: number }
    download: { id: string; status: string; inserted: number } | null
  }>('/library/status')
  const job = library.data?.download
  useEffect(() => {
    if (!job || !['pending', 'running', 'cancelling'].includes(job.status))
      return
    const timer = setInterval(library.refresh, 2000)
    return () => clearInterval(timer)
  }, [job?.status, library.refresh])
  const remaining = skills.data ? skills.data.games - skills.data.reviewed : 0
  const states: Record<string, string> = {
    pending: 'в очереди',
    running: 'загружается',
    complete: 'завершена',
    cancelled: 'остановлена',
    failed: 'ошибка',
    cancelling: 'останавливается',
  }
  return (
    <div className="dashboard-bottom">
      <section className="panel form">
        <h2>Умная тренировка дня · 20 минут</h2>
        {plan.data ? (
          <>
            <p>
              Выполнено {plan.data.completed}/{plan.data.total} · Серия дней{' '}
              {plan.data.streak}
            </p>
            <progress max={plan.data.total || 1} value={plan.data.completed} />
            <a className="btn primary" href="#daily">
              {plan.data.completed ? 'Открыть тренировку' : 'Начать тренировку'}
            </a>
          </>
        ) : (
          <Loading error={plan.error} />
        )}
        <button onClick={() => askCoach(auditSource)}>
          Обновить фокус недели с ИИ
        </button>
        <h3>Статус базы</h3>
        {skills.data && (
          <p>
            Импортировано {skills.data.games} · проанализировано{' '}
            {skills.data.reviewed}
          </p>
        )}
        {remaining > 0 && (
          <Batch
            label={'Проанализировать оставшиеся ' + remaining + ' партий'}
            onDone={skills.refresh}
          />
        )}
        {library.data && (
          <small>
            Задач в библиотеке {library.data.counts.lib_puzzles} · Загрузка
            Lichess{' '}
            {job
              ? (states[job.status] || job.status) + ' (' + job.inserted + ')'
              : 'не запускалась'}
          </small>
        )}
      </section>
      <section className="panel form">
        <h2>Дерево навыков · 1000 → 1800</h2>
        {!skills.data && <Loading error={skills.error} />}
        {skills.data?.branches.map(([name, n, total]) => (
          <label key={name}>
            {name} · {n}/{total}
            <progress value={n} max={total || 1} />
          </label>
        ))}
      </section>
    </div>
  )
}
