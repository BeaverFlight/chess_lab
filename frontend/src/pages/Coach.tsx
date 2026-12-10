import { useState } from 'react'
import { Clipboard, Download } from 'lucide-react'
import { api, download, message, useData } from '../api/client'
import { Plan } from '../types'
import { Header, Notice } from '../components/ui'
export default function Coach({ gameId }: { gameId?: string }) {
  const [cat, setCat] = useState(''),
    [last, setLast] = useState(''),
    [rated, setRated] = useState(true)
  const [preview, setPreview] = useState<
    | (Plan & {
        weekly_focus?: { title: string } | null
        custom_drills: unknown[]
        repertoire_updates: unknown[]
        sparring_tasks: unknown[]
      })
    | null
  >(null)
  const query = new URLSearchParams({
    category: cat,
    rated_only: String(rated),
    ...(last ? { last_n: last } : {}),
  })
  const { data: d, error } = useData<string>(
      gameId ? '/coach/dossier/game/' + gameId : '/coach/dossier?' + query,
    ),
    plans = useData<Plan[]>('/coach/plans')
  const [json, setJson] = useState(''),
    [note, status] = useState('')
  async function inspect() {
    try {
      let value
      try {
        const block =
          json.match(/```json\s*([\s\S]*?)```/i) ??
          json.match(/```\s*([\s\S]*?)```/)
        value = JSON.parse(block ? block[1] : json.trim())
      } catch {
        throw new Error('Проверьте синтаксис JSON')
      }
      setPreview(await api('/coach/preview', 'POST', value))
      status('')
    } catch (e) {
      status(message(e))
    }
  }
  async function save() {
    if (!preview) return
    try {
      await api('/coach/plans', 'POST', preview)
      setPreview(null)
      setJson('')
      plans.refresh()
      status('План тренера сохранён')
    } catch (e) {
      status(message(e))
    }
  }
  return (
    <>
      <Header
        title="ИИ-тренер"
        description="Передайте досье выбранному тренеру и верните его план в лабораторию."
      />
      <div className="columns">
        <section className="panel form">
          <h2>{gameId ? 'Досье партии №' + gameId : 'Досье игрока'}</h2>
          {gameId ? (
            <a href="#coach">К сводному досье</a>
          ) : (
            <div className="toolbar">
              <label>
                Контроль
                <select value={cat} onChange={(e) => setCat(e.target.value)}>
                  {['', 'Пуля', 'Блиц', 'Рапид', 'Классика', 'Другое'].map(
                    (c) => (
                      <option key={c} value={c}>
                        {c || 'Все'}
                      </option>
                    ),
                  )}
                </select>
              </label>
              <label>
                Последние N
                <input
                  type="number"
                  value={last}
                  min="1"
                  onChange={(e) => setLast(e.target.value)}
                />
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={rated}
                  onChange={(e) => setRated(e.target.checked)}
                />{' '}
                Рейтинговые
              </label>
            </div>
          )}
          <p>
            Статистика, критические позиции и формат ответа для внешнего ИИ.
          </p>
          <textarea
            aria-label="Досье Markdown"
            rows={10}
            value={d || ''}
            readOnly
          />
          <div className="toolbar">
            <button
              disabled={!d}
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(d!)
                  status('Досье скопировано')
                } catch {
                  status('Выделите и скопируйте текст досье вручную')
                }
              }}
            >
              <Clipboard size={15} /> Копировать
            </button>
            <button
              disabled={!d}
              onClick={() => download('chesslab-dossier.md', d!)}
            >
              <Download size={15} /> Markdown
            </button>
          </div>
        </section>
        <section className="panel form">
          <h2>Ответ тренера</h2>
          <p>Вставьте JSON в формате coach_prescription_v1 из конца досье.</p>
          <textarea
            aria-label="Ответ тренера JSON"
            rows={10}
            value={json}
            onChange={(e) => {
              setJson(e.target.value)
              setPreview(null)
            }}
            placeholder={'{"schema_version": "coach_prescription_v1", …}'}
          />
          <button className="primary" disabled={!json.trim()} onClick={inspect}>
            Предпросмотр
          </button>
          {preview && (
            <div>
              <h3>{preview.summary}</h3>
              <p>
                Задания: {preview.tasks.length} · Задачи:{' '}
                {preview.custom_drills.length} · Главы:{' '}
                {preview.repertoire_updates.length} · Спарринги:{' '}
                {preview.sparring_tasks.length}
              </p>
              {preview.weekly_focus && (
                <p>Фокус: {preview.weekly_focus.title}</p>
              )}
              <details>
                <summary>Содержимое плана</summary>
                <pre style={{ whiteSpace: 'pre-wrap' }}>
                  {JSON.stringify(preview, null, 2)}
                </pre>
              </details>
              <button className="primary" onClick={save}>
                Сохранить план
              </button>
            </div>
          )}
        </section>
      </div>
      <Notice text={note || error || plans.error} />
      {plans.data?.map((p) => (
        <section key={p.id} className="panel">
          <small>{p.created} UTC</small>
          <h2>План тренировки</h2>
          <p>{p.summary}</p>
          {p.tasks.map((t, i) => (
            <div className="assignment" key={i}>
              <strong>{t.title}</strong>
              <p>{t.instruction}</p>
              {t.fen && (
                <a
                  className="sub-link"
                  href={'#sandbox/' + encodeURIComponent(t.fen)}
                >
                  Разобрать на доске →
                </a>
              )}
            </div>
          ))}
        </section>
      ))}
    </>
  )
}
