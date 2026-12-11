import { useEffect, useState } from 'react'
import { Cpu } from 'lucide-react'
import { api, message, useData } from '../api/client'
import { Job, Settings } from '../types'
import { Notice } from './ui'
export function Batch({
  ids = [], label,
  onDone,
}: {
  label?: string
  ids?: number[]
  onDone: () => void
}) {
  const {data:profile}=useData<Settings>('/settings')
  const [job, setJob] = useState<Job | null>(null),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false),
    [mode,setMode] = useState('standard'), [piece,setPiece] = useState(''), [phase,setPhase] = useState('')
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
        mode,
        diagnostic_filter:mode==='diagnostic'?{...(piece?{target_piece:piece}:{}),...(phase?{target_phase:phase}:{})}:{},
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
  async function stop() {
    if (!job) return
    setBusy(true)
    try {
      setJob(await api<Job>('/engine/jobs/' + job.id + '/stop', 'POST'))
      onDone()
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  const t = job?.telemetry
  const reasons: Record<string,string> = {all:'все ходы',score_jump:'скачок оценки',mate:'матовая оценка',critical_gap:'критический разрыв вариантов',volatility:'колебания оценки',recent_switch:'недавняя смена лучшего хода',diagnostic:'диагностический фильтр'}
  const phases: Record<string, string> = {
    starting: 'Запуск движка', prepare: 'Подготовка партии', quick_before: 'Первый проход · до хода',
    quick_after: 'Первый проход · после хода', deep_before: 'Уточнение · до хода',
    deep_after: 'Уточнение · после хода', classify: 'Классификация', save: 'Сохранение',
    finished: 'Завершён', failed: 'Ошибка', interrupted: 'Остановлен',
  }
  return (
    <div className="batch">
      <label>Режим анализа <select disabled={job?.status==='running'} value={mode} onChange={e=>setMode(e.target.value)}>
        <option value="fast">Быстрый</option><option value="standard">Двухпроходный (стандартный)</option>
        <option value="adaptive">Адаптивный</option><option value="research">Исследовательский</option>
        <option value="diagnostic">Диагностический</option>
      </select></label>
      {profile&&<small style={{width:'100%'}}>
        {mode==='fast'?`Цель: D${profile.fast_depth} / MultiPV ${profile.fast_multipv}`:
          mode==='research'?`Цель: D${profile.research_depth} / MultiPV ${profile.research_multipv}`:
          `Первый проход: D${profile.quick_depth} / PV${profile.quick_multipv} · уточнение: D${profile.deep_depth} / PV${profile.deep_multipv}`+
          (mode==='standard'?(profile.refine_all?' · все ходы':' · только подозрительные ходы'):mode==='adaptive'?' · по конкретным причинам нестабильности':' · по фильтру и ошибкам')}
        {' · лимит '+(profile.position_time_limit||'без мягкого ограничения')+(profile.position_time_limit?' с':'')}.
        {' '}Настраивается в разделе «Профили анализа».
      </small>}
      {mode==='diagnostic'&&<><label>Фигура <select value={piece} onChange={e=>setPiece(e.target.value)}>
        <option value="">Все</option>{[['P','Пешка'],['N','Конь'],['B','Слон'],['R','Ладья'],['Q','Ферзь'],['K','Король']].map(([v,l])=><option key={v} value={v}>{l}</option>)}
      </select></label><label>Стадия <select value={phase} onChange={e=>setPhase(e.target.value)}>
        <option value="">Все</option>{['Дебют','Миттельшпиль','Эндшпиль'].map(v=><option key={v}>{v}</option>)}</select></label></>}
      <button
        disabled={busy || job?.status === 'running' || (mode==='diagnostic'&&!piece&&!phase)}
        onClick={() => start()}
      >
        <Cpu size={16} />
        {job?.status === 'running'
          ? 'Анализ ' + job.done + ' / ' + job.total
          : ids.length === 1
            ? 'Анализ партии'
            : (label || 'Анализ пакета')}
      </button>
      {(job?.status === 'interrupted' || job?.status === 'failed') && (
        <button onClick={() => start(true)}>Возобновить пакет</button>
      )}
      {job?.status === 'running' && (
        <>
          <progress max={job.total || 1} value={job.done} />
          <button disabled={busy} onClick={stop}>Остановить анализ</button>
        </>
      )}
      {t && job && (
        <section style={{ width: '100%', flexBasis: '100%' }}>
          <h3>Диагностика пакета №{job.id}</h3>
          <p>Выбрано: {t.requested_games} · Пропущено разобранных: {t.skipped_games} ·
            Успешно: {job.completed_ids?.length ?? 0}/{job.total} · Время: {Math.round(t.elapsed)} с</p>
          <p>Сохранено полуходов: {t.saved_plies ?? 0}/{t.total_plies ?? '—'} ·
            Попаданий в кэш: {t.cache_hits ?? 0} · Поисков ниже цели: {t.truncated_searches ?? 0}</p>
          <p>Частичных сохранений: {t.partial_saved ?? 0} · Повторных поисков: {t.retries ?? 0} ·
            Ожиданий общего поиска: {t.singleflight_waits ?? 0} · PV-подсказок: {t.pv_hints ?? 0}</p>
          {t.refinements!=null&&<p>Уточнений запрошено: {t.refinements}{Object.entries(t.refinement_reasons??{}).map(([k,v])=>' · '+(reasons[k]||k)+': '+v)}</p>}
          {t.cache_sources && <p>Локальный: {t.cache_sources.local ?? 0} · SQLite: {t.cache_sources.sqlite ?? 0} ·
            Старый: {t.cache_sources.legacy ?? 0} · Общий поиск: {t.cache_sources.singleflight ?? 0} · Частичный: {t.cache_sources.partial_local ?? 0}</p>}
          {!!t.truncated_searches && <p>Часть оценок получена на меньшей глубине: учитывайте это при интерпретации статистики.</p>}
          {job.status !== 'running' && <small>Последний снимок задания. Воркеры могут оставаться запущенными для повторного использования.</small>}
          <p>План: {t.settings.workers} движков × {t.settings.threads} UCI-потоков
            ({t.settings.requested_workers} × {t.settings.requested_threads} запрошено);
            доступно логических CPU: {t.settings.cpu_budget}. Хэш: {t.settings.hash_mb} МБ на движок.</p>
          <p>Глубина: {t.settings.quick_depth}/{t.settings.deep_depth} · MultiPV: {t.settings.quick_multipv ?? 2}/{t.settings.deep_multipv ?? 3} ·
            Лимит поиска: {t.settings.position_time_limit || 'без мягкого лимита'} {t.settings.position_time_limit ? 'с' : ''}.
            Настройки зафиксированы при старте.</p>
          <small>Путь к движку: {t.settings.engine_path}</small>
          {t.workers.map((w) => (
            <div className="panel" key={w.id} style={{ marginTop: 8 }}>
              <strong>Движок {w.id} · {phases[w.phase] || w.phase}</strong>
              {w.engine && <p>{w.engine.name} · PID {w.engine.pid} · Threads: {w.engine.threads ?? 'не поддерживается'} · Hash: {w.engine.hash_mb ?? 'не поддерживается'} МБ</p>}
              {w.engine && <small>Параметры применены через UCI configure, ответ readyok получен. Системные потоки ОС могут отличаться.</small>}
              {w.game_id != null && <p>Партия №{w.game_id} · Полуходы: {w.done_plies ?? 0}/{w.total_plies ?? 0} · {w.san ?? ''}</p>}
              {!!w.total_plies && <progress max={w.total_plies} value={w.done_plies ?? 0} />}
              {w.phase.includes('_') && <p>Глубина {w.search?.depth ?? '—'}/{w.target_depth} · MultiPV {w.multipv} ·
                Узлы {w.search?.nodes?.toLocaleString('ru-RU') ?? '—'} · NPS {w.search?.nps?.toLocaleString('ru-RU') ?? '—'} ·
                Поиск {w.phase_elapsed ?? 0} с · {w.search?.source === 'cache' ? 'Кэш' : w.search?.source === 'terminal' ? 'Конечная позиция' : w.search?.source === 'waiting' ? 'Ожидание общего поиска' : 'UCI'}</p>}
              {w.phase.includes('_') && (w.info_age ?? w.phase_elapsed ?? 0) > 10 && <p>Давно нет нового UCI info; это может быть длительный поиск.</p>}
              {w.refinement_reason&&<p>Причина уточнения: {reasons[w.refinement_reason]||w.refinement_reason}</p>}
              {w.search?.completed_depth != null && <p>Завершённая итерация: {w.search.completed_depth} · Hashfull: {w.search.hashfull ?? '—'} ‰</p>}
              {w.search?.pv_hint && <p>Подсказка из ранее рассчитанной ветки (глубина родителя {w.search.pv_hint.root_depth}): {w.search.pv_hint.pv.join(' ')}. Не является оценкой позиции.</p>}
              {!!w.truncated_searches && <p>Поисков ниже целевой глубины: {w.truncated_searches}</p>}
              {w.error && <Notice text={w.error} />}
            </div>
          ))}
        </section>
      )}
      <Notice
        text={
          error ||
          job?.errors[0] ||
          (job?.status === 'complete'
            ? 'Завершено партий: ' + (job.completed_ids?.length ?? job.done)
            : job?.status === 'interrupted'
              ? 'Предыдущий анализ был прерван'
              : '')
        }
      />
    </div>
  )
}
