import { useEffect, useState } from 'react'
import { Cpu } from 'lucide-react'
import { api, message } from '../api/client'
import { Job } from '../types'
import { Notice } from './ui'
export function Batch({
  ids = [],
  onDone,
}: {
  ids?: number[]
  onDone: () => void
}) {
  const [job, setJob] = useState<Job | null>(null),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false)
  useEffect(() => {
    let active = true
    api<Job | null>('/engine/jobs/latest')
      .then((j) => {
        if (active) setJob(j)
      })
      .catch((e) => {
        if (active) setError(message(e))
      })
    return () => {
      active = false
    }
  }, [])
  useEffect(() => {
    if (job?.status !== 'running') return
    const feed = new EventSource('/api/engine/jobs/' + job.id + '/events')
    feed.onmessage = (e) => {
      const j: Job = JSON.parse(e.data)
      setJob(j)
      setError('')
      if (j.status !== 'running') {
        feed.close()
        onDone()
      }
    }
    feed.onerror = () => {
      setError('Соединение с очередью прервано, повторное подключение…')
    }
    return () => feed.close()
  }, [job?.id, job?.status, onDone])
  async function start(resume = false) {
    setBusy(true)
    setError('')
    try {
      const { id } = await api<{ id: number }>('/engine/jobs', 'POST', {
        ids,
        only_unreviewed: ids.length !== 1,
        resume_id: resume ? job?.id : null,
      })
      setJob({ id, status: 'running', done: 0, total: ids.length, errors: [] })
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="batch">
      <button
        disabled={busy || job?.status === 'running'}
        onClick={() => start()}
      >
        <Cpu size={16} />
        {job?.status === 'running'
          ? 'Анализ ' + job.done + ' / ' + job.total
          : ids.length === 1
            ? 'Анализ партии'
            : 'Анализ пакета'}
      </button>
      {(job?.status === 'interrupted' || job?.status === 'failed') && (
        <button onClick={() => start(true)}>Возобновить пакет</button>
      )}
      {job?.status === 'running' && (
        <progress max={job.total || 1} value={job.done} />
      )}
      <Notice
        text={
          error ||
          job?.errors[0] ||
          (job?.status === 'complete'
            ? 'Завершено партий: ' + job.done
            : job?.status === 'interrupted'
              ? 'Предыдущий анализ был прерван'
              : '')
        }
      />
    </div>
  )
}
