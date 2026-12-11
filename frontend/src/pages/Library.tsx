import { useCoachSources } from '../components/CoachDrawer'
import { useState } from 'react'
import { Plus, ScanLine, BookOpen } from 'lucide-react'
import { api, message, useData } from '../api/client'
import { Chapter, ChapterItem, Side } from '../types'
import { Empty, Header, Loading, Notice, RowLink, go } from '../components/ui'
import { fenPgn } from '../components/tree'
interface Deviation {
  game_id: number
  players: string
  ply: number
  san: string
  expected: string[]
}
export default function Library({ repertoire, selectedSide }: { repertoire: boolean; selectedSide?: Side }) {
  const kind = repertoire ? 'repertoire' : 'study'
  const { data, error, refresh } = useData<ChapterItem[]>(
    '/studies?kind=' + kind,
  )
  const [create, setCreate] = useState(false),
    [title, setTitle] = useState(''),
    [pgn, setPgn] = useState(''),
    [fen, setFen] = useState('')
  const [side, setSide] = useState<Side>(selectedSide||'white'),
    [note, status] = useState(''),
    [radar, setRadar] = useState<Deviation[]>()
  const chapters=data?.filter(c=>!selectedSide||c.side===selectedSide)
  useCoachSources(
    (chapters || []).map((c) => ({
      label: c.title,
      url: '/coach/context/study/' + c.id,
      preset: repertoire ? 'repertoire' : 'lesson',
    })),
  )
  async function add() {
    try {
      const c = await api<Chapter>('/studies', 'POST', {
        title,
        kind,
        side,
        pgn: pgn.trim() || (fen.trim() ? fenPgn(fen.trim()) : '*'),
      })
      go((repertoire ? 'line/' : 'chapter/') + c.id)
    } catch (e) {
      status(message(e))
    }
  }
  async function importBook() {
    try {
      const result = await api<{ chapters: number }>('/studies/book', 'POST', {
        title,
        kind,
        side,
        pgn,
      })
      status('Импортировано глав: ' + result.chapters)
      setCreate(false)
      refresh()
    } catch (e) {
      status(message(e))
    }
  }
  return (
    <>
      <Header
        title={repertoire ? 'Мой репертуар' : 'Книги и этюды'}
        description={
          repertoire
            ? 'Дебютные линии за оба цвета и отклонения в сыгранных партиях.'
            : 'Главы, варианты и заметки на интерактивной доске.'
        }
        action={
          <button className="primary" onClick={() => setCreate(!create)}>
            <Plus size={16} /> Новая глава
          </button>
        }
      />
      {create && (
        <section className="panel form measure">
          <h2>Новая глава</h2>
          <label>
            Название
            <input value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label>
            Сторона
            <select
              value={side}
              onChange={(e) => setSide(e.target.value as Side)}
            >
              <option value="white">Белые</option>
              <option value="black">Чёрные</option>
            </select>
          </label>
          <label>
            Начальная позиция FEN
            <input
              disabled={!!pgn.trim()}
              value={fen}
              placeholder="Стандартная расстановка"
              onChange={(e) => setFen(e.target.value)}
            />
          </label>
          <label>
            Или запись PGN с вариантами
            <textarea
              rows={4}
              value={pgn}
              onChange={(e) => setPgn(e.target.value)}
            />
          </label>
          <label>
            Открыть файл PGN
            <input
              type="file"
              accept=".pgn"
              onChange={async (e) => {
                const f = e.target.files?.[0]
                if (f) {
                  setPgn(await f.text())
                  if (!title) setTitle(f.name.replace(/\.pgn$/i, ''))
                }
              }}
            />
          </label>
          <button disabled={!title.trim()} onClick={add}>
            Создать и открыть
          </button>
          {(
            <button
              disabled={!title.trim() || !pgn.trim()}
              onClick={importBook}
            >
              Импортировать все партии PGN как главы
            </button>
          )}
        </section>
      )}
      <section className="panel">
        <h2>{repertoire ? 'Дебютные главы' : 'Коллекция глав'}</h2>
        {!chapters ? (
          <Loading error={error} />
        ) : chapters.length ? (
          chapters.map((c) => (
            <RowLink key={c.id} to={(repertoire ? 'line/' : 'chapter/') + c.id}>
              <BookOpen size={18} />
              <span className="grow">
                <strong>{c.title}</strong>
                <small>
                  {c.side === 'white' ? 'За белых' : 'За чёрных'} ·{' '}
                  {c.book && c.book + ' · '}
                  {c.updated}
                </small>
              </span>
            </RowLink>
          ))
        ) : (
          <Empty title="Пока нет глав">
            Начните с чистой доски, позиции FEN или главы из PGN.
          </Empty>
        )}
      </section>
      {repertoire ? (
        <section className="panel">
          <div className="spread">
            <h2>Радар отклонений</h2>
            <button
              onClick={async () => {
                try {
                  setRadar(await api<Deviation[]>('/repertoire/deviations'))
                  status('')
                } catch (e) {
                  status(message(e))
                }
              }}
            >
              <ScanLine size={16} /> Проверить партии
            </button>
          </div>
          <p>
            Первый собственный ход вне сохранённых линий в знакомой позиции.
          </p>
          {radar?.map((d) => (
            <RowLink
              to={'game/' + d.game_id + '/' + (d.ply - 1)}
              key={d.game_id}
            >
              <span className="grow">
                <strong>{d.players}</strong>
                <small>
                  Сыграно {d.san} · В репертуаре {d.expected.join(', ')}
                </small>
              </span>
            </RowLink>
          ))}
          {radar?.length === 0 && (
            <small>Отклонений в изученных позициях не найдено.</small>
          )}
        </section>
      ) : (
        <a className="btn" href="#sandbox">
          Открыть свободную доску
        </a>
      )}
      <Notice text={note} />
    </>
  )
}
