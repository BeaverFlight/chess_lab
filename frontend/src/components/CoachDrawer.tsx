import { useEffect, useRef, useState } from 'react'
import { MessagesSquare, X } from 'lucide-react'
import { api, message, useData } from '../api/client'
import type { Settings } from '../types'

export type CoachSource = { label: string; url: string; preset: string }
export const auditSource = {
  label: 'Аудит партий',
  url: '/coach/context/analytics',
  preset: 'training',
}
export function askCoach(source?: CoachSource, copy = false) {
  window.dispatchEvent(
    new CustomEvent('coach-open', { detail: { source, copy } }),
  )
}
export function useCoachSources(items: CoachSource[]) {
  const serialized = JSON.stringify(items)
  useEffect(() => {
    const current = () => JSON.parse(serialized) as CoachSource[]
    const handler = (event: Event) =>
      (event as CustomEvent<(sources: CoachSource[]) => void>).detail(current())
    window.addEventListener('coach-sources', handler)
    return () => window.removeEventListener('coach-sources', handler)
  }, [serialized])
}
type ActionReport = {
  index: number
  type: string
  status: string
  reason: string
  counts: Record<string, number>
}
type Report = {
  id: number | null
  title: string
  summary_md: string
  actions: ActionReport[]
}
const names: Record<string, string> = {
  coach_prescription_v1: 'План тренера',
  annotate_game: 'Аннотации партии',
  upsert_repertoire: 'Дебютная ветка',
  create_study: 'Глава книги',
  create_master_lesson: 'Урок по партии мастера',
  create_puzzles: 'Задачи',
  create_sparring: 'Спарринг',
  set_weekly_plan: 'План недели',
  create_woodpecker_set: 'Набор дятла',
}
const presets = {
  game: 'Разобрать и прокомментировать партию',
  training: 'Собрать тренировку и задачи',
  repertoire: 'Дополнить репертуар',
  lesson: 'Создать урок',
  all: 'Полный режим тренера',
}
export function CoachDrawer() {
  const dialog = useRef<HTMLDialogElement>(null)
  const [sources, setSources] = useState([auditSource]),
    [index, choose] = useState(0),
    [preset, setPreset] = useState('game')
  const [prompt, setPrompt] = useState(''),
    [answer, setAnswer] = useState(''),
    [report, setReport] = useState<Report>(),
    [selected, select] = useState<number[]>([])
  const [note, status] = useState(''),
    [busy, working] = useState(false),
    [visible, show] = useState(false)
  const history =
    useData<{ id: number; title: string; undone: number }[]>('/coach/patches')
  const config = useData<Settings>('/settings')
  useEffect(() => {
    function open(event: Event) {
      let options: CoachSource[] = []
      window.dispatchEvent(
        new CustomEvent('coach-sources', {
          detail: (items: CoachSource[]) => {
            options = items
          },
        }),
      )
      const { source: requested, copy } = (
        event as CustomEvent<{ source?: CoachSource; copy: boolean }>
      ).detail
      if (requested && !options.some((s) => s.url === requested.url))
        options.unshift(requested)
      if (!options.length) options = [auditSource]
      const i = Math.max(
        0,
        options.findIndex((s) => s.url === requested?.url),
      )
      setSources(options)
      choose(i)
      setPreset(options[i].preset)
      setPrompt('')
      status('')
      show(true)
      dialog.current?.showModal()
      if (copy)
        void run(async () => {
          const text = await loadContext(options[i], options[i].preset)
          await copyContext(text)
        })
    }
    window.addEventListener('coach-open', open)
    return () => window.removeEventListener('coach-open', open)
  }, [])
  useEffect(() => {
    if (visible) {
      history.refresh()
      config.refresh()
    }
  }, [visible])
  async function run(task: () => Promise<void>) {
    working(true)
    status('')
    try {
      await task()
    } catch (e) {
      status(message(e))
    } finally {
      working(false)
    }
  }
  function changeSource(i: number) {
    choose(i)
    setPreset(sources[i].preset)
    setPrompt('')
  }
  async function context() {
    if (prompt) return prompt
    return loadContext(sources[index], preset)
  }
  async function loadContext(source: CoachSource, goal: string) {
    const url = source.url
    const text = await api<string>(
      url + (url.includes('?') ? '&' : '?') + 'preset=' + goal,
    )
    setPrompt(text)
    return text
  }
  async function copyContext(text: string) {
    try {
      await navigator.clipboard.writeText(text)
      status('Пакет скопирован')
    } catch {
      status('Пакет готов. Откройте «Посмотреть пакет» и скопируйте текст.')
    }
  }
  function changed() {
    history.refresh()
    window.dispatchEvent(new Event('coach-applied'))
  }
  return (
    <>
      <button onClick={() => askCoach()}>
        <MessagesSquare size={15} />
        ИИ-тренер
      </button>
      <dialog
        ref={dialog}
        className="coach-drawer"
        onClose={() => {
          show(false)
        }}
      >
        <header className="spread">
          <h2>ИИ-тренер</h2>
          <button
            aria-label="Закрыть панель"
            onClick={() => dialog.current?.close()}
          >
            <X size={18} />
          </button>
        </header>
        <fieldset disabled={busy} className="form">
          <label>
            Контекст
            <select
              value={index}
              onChange={(e) => changeSource(+e.target.value)}
            >
              {sources.map((s, i) => (
                <option value={i} key={s.url}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Цель
            <select
              value={preset}
              onChange={(e) => {
                setPreset(e.target.value)
                setPrompt('')
              }}
            >
              {Object.entries(presets).map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <div className="toolbar">
            <button
              onClick={() =>
                run(async () => {
                  const text = await context()
                  await copyContext(text)
                })
              }
            >
              Скопировать промпт
            </button>
            {config.data?.llm_base_url && config.data?.llm_model && (
              <button
                onClick={() =>
                  run(async () => {
                    const res = await api<{ text: string }>(
                      '/coach/direct',
                      'POST',
                      { text: await context() },
                    )
                    setAnswer(res.text)
                    setReport(undefined)
                  })
                }
              >
                Отправить напрямую в LLM
              </button>
            )}
          </div>
          {prompt && (
            <details>
              <summary>Посмотреть пакет</summary>
              <textarea readOnly value={prompt} aria-label="Пакет для ИИ" />
            </details>
          )}
          <label>
            Ответ ИИ
            <textarea
              value={answer}
              rows={6}
              onChange={(e) => {
                setAnswer(e.target.value)
                setReport(undefined)
              }}
            />
          </label>
          <button
            disabled={!answer.trim()}
            onClick={() =>
              run(async () => {
                const r = await api<Report>('/coach/patch/preview', 'POST', {
                  text: answer,
                })
                setReport(r)
                select(
                  r.actions
                    .filter((a) => a.status === 'ok')
                    .map((a) => a.index),
                )
              })
            }
          >
            Проверить ответ
          </button>
          {report && (
            <section>
              <h3>{report.title}</h3>
              <p>{report.summary_md}</p>
              {report.actions.map((a) => (
                <label className="patch-action" key={a.index}>
                  <input
                    type="checkbox"
                    disabled={a.status !== 'ok' || !!report.id}
                    checked={selected.includes(a.index)}
                    onChange={(e) =>
                      select(
                        e.target.checked
                          ? [...selected, a.index]
                          : selected.filter((i) => i !== a.index),
                      )
                    }
                  />
                  <span>
                    {names[a.type] || a.type}
                    <small className="block">
                      {a.reason ||
                        Object.entries(a.counts)
                          .map(([k, v]) => k + ': ' + v)
                          .join(' · ')}
                    </small>
                  </span>
                </label>
              ))}
              <button
                className="primary"
                disabled={!selected.length || !!report.id}
                onClick={() =>
                  run(async () => {
                    const r = await api<Report>('/coach/patch/apply', 'POST', {
                      text: answer,
                      selected,
                    })
                    setReport(r)
                    status(
                      r.id ? 'Выбранные действия применены' : 'Изменений нет',
                    )
                    changed()
                  })
                }
              >
                Применить выбранные действия
              </button>
            </section>
          )}
          {!!history.data?.length && (
            <details>
              <summary>История и откат</summary>
              {history.data.map((p) => (
                <div className="stat-line" key={p.id}>
                  {p.title}
                  {p.undone ? (
                    <small>Отменён</small>
                  ) : (
                    <button
                      onClick={() =>
                        run(async () => {
                          await api('/coach/patch/' + p.id + '/undo', 'POST')
                          setReport(undefined)
                          changed()
                          status('Изменения патча отменены')
                        })
                      }
                    >
                      Отменить патч
                    </button>
                  )}
                </div>
              ))}
            </details>
          )}
        </fieldset>
        <p role="status">{busy ? 'Обработка…' : note}</p>
      </dialog>
    </>
  )
}
