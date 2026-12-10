import { useState } from 'react'
import { ArrowDownToLine, Search } from 'lucide-react'
import { api, message, useData } from '../api/client'
import { Game, Settings } from '../types'
import { Batch } from '../components/Batch'
import { Category, Header, Empty, Notice, Loading } from '../components/ui'
import { GameRows } from './Dashboard'
export function GamesList() {
  const [q, setQ] = useState(''),
    [cat, setCat] = useState(''),
    [page, setPage] = useState(0)
  const [selected, setSelected] = useState<number[]>([])
  const { data, error, refresh } = useData<Game[]>(
    '/games?' +
      new URLSearchParams({
        q,
        category: cat,
        limit: '50',
        offset: String(page * 50),
      }),
  )
  return (
    <>
      <Header
        title="База партий"
        description="Поиск по игрокам и дебютам, импорт и пакетный разбор."
        action={
          <a className="btn primary" href="#import">
            <ArrowDownToLine size={16} />
            Импорт партий
          </a>
        }
      />
      <div className="panel">
        <div className="toolbar">
          <label className="search">
            <Search size={16} />
            <input
              aria-label="Поиск партий"
              placeholder="Игрок или дебют"
              value={q}
              onChange={(e) => {
                setQ(e.target.value)
                setPage(0)
              }}
            />
          </label>
          <Category
            value={cat}
            set={(v) => {
              setCat(v)
              setPage(0)
            }}
          />
        </div>
        {!data ? (
          <Loading error={error} />
        ) : data.length ? (
          <GameRows
            games={data}
            selected={selected}
            toggle={(id) =>
              setSelected((prev) =>
                prev.includes(id)
                  ? prev.filter((x) => x !== id)
                  : [...prev, id],
              )
            }
          />
        ) : (
          <Empty title="Партий не найдено">
            Измените фильтры или добавьте PGN.
          </Empty>
        )}
        <div className="toolbar pagination">
          <button disabled={!page} onClick={() => setPage((p) => p - 1)}>
            Назад
          </button>
          <small>Страница {page + 1}</small>
          <button
            disabled={data?.length !== 50}
            onClick={() => setPage((p) => p + 1)}
          >
            Далее
          </button>
        </div>
      </div>
      <section className="panel">
        <h2>Пакетный анализ</h2>
        <p>
          {selected.length
            ? 'Выбрано партий: ' + selected.length
            : 'Отметьте партии в списке или запустите анализ всей коллекции.'}
        </p>
        <Batch ids={selected} onDone={refresh} />
      </section>
    </>
  )
}
export function ImportGames() {
  const [text, setText] = useState(''),
    [user, setUser] = useState<string | null>(null),
    [months, setMonths] = useState(1)
  const { data } = useData<Settings>('/settings')
  const [note, setNote] = useState(''),
    [busy, setBusy] = useState(false)
  async function run(sync: boolean) {
    setBusy(true)
    setNote('')
    try {
      const r = await api<{
        added: number
        duplicates: number
        skipped?: number
      }>(
        sync ? '/games/sync' : '/games/import',
        'POST',
        sync
          ? { username: user ?? data?.username ?? '', months }
          : { pgn: text },
      )
      setNote(
        'Добавлено: ' +
          r.added +
          ' · Дубликатов: ' +
          r.duplicates +
          (r.skipped ? ' · Пропущено: ' + r.skipped : ''),
      )
    } catch (e) {
      setNote(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <Header
        title="Импорт партий"
        description="Файлы PGN и публичный архив Chess.com попадают в общую коллекцию."
      />
      <div className="columns">
        <section className="panel form">
          <h2>Файл PGN</h2>
          <label>
            Выберите файл
            <input
              type="file"
              accept=".pgn,text/plain"
              onChange={async (e) => {
                const file = e.target.files?.[0]
                if (file) setText(await file.text())
              }}
            />
          </label>
          <label>
            Или вставьте запись
            <textarea
              rows={8}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={'[White "Имя игрока"]'}
            />
          </label>
          <button
            className="primary"
            disabled={!text.trim() || busy}
            onClick={() => run(false)}
          >
            Импортировать PGN
          </button>
        </section>
        <section className="panel form">
          <h2>Архив Chess.com</h2>
          <label>
            Имя игрока
            <input
              value={user ?? data?.username ?? ''}
              onChange={(e) => setUser(e.target.value)}
            />
          </label>
          <label>
            Последние месячные архивы
            <input
              type="number"
              min="1"
              max="120"
              value={months}
              onChange={(e) => setMonths(Number(e.target.value))}
            />
          </label>
          <button disabled={busy} onClick={() => run(true)}>
            Синхронизировать
          </button>
          <p>
            Для персональной аналитики укажите своё игровое имя в настройках.
          </p>
        </section>
      </div>
      <Notice text={busy ? 'Идёт импорт…' : note} />
      <a className="sub-link" href="#games">
        Открыть базу партий →
      </a>
    </>
  )
}
