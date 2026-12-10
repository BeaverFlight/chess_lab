import { useState } from 'react'
import { Clipboard, Download } from 'lucide-react'
import { api, download, message, useData } from '../api/client'
import { Plan } from '../types'
import { Header, Notice } from '../components/ui'
export default function Coach() {
  const { data: d, error } = useData<string>('/coach/dossier'),
    plans = useData<Plan[]>('/coach/plans')
  const [json, setJson] = useState(''),
    [note, status] = useState('')
  async function save() {
    try {
      let value
      try {
        value = JSON.parse(json.trim().replace(/^```(?:json)?\s*|\s*```$/g, ''))
      } catch {
        throw new Error('Проверьте синтаксис JSON')
      }
      await api('/coach/plans', 'POST', value)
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
          <h2>Досье игрока</h2>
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
            onChange={(e) => setJson(e.target.value)}
            placeholder={'{"schema_version": "coach_prescription_v1", …}'}
          />
          <button className="primary" disabled={!json.trim()} onClick={save}>
            Сохранить план
          </button>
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
