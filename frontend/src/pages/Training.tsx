import { useCoachSources, askCoach } from '../components/CoachDrawer'
import { Focus } from '../components/Focus'
import { themeNames } from '../components/themes'
import { useEffect, useRef, useState } from 'react'
import { Chess } from 'chess.js'
import { Crosshair } from 'lucide-react'
import { api, message, useData } from '../api/client'
import { Puzzle, Answer } from '../types'
import { ChessBoard } from '../components/ChessBoard'
import { push } from '../components/tree'
import { Empty, Header, Notice } from '../components/ui'
export default function Training() {
  const [source, setSource] = useState(''),
    [puzzle, setPuzzle] = useState<Puzzle | null>(null),
    [fen, setFen] = useState(''),
    [moves, setMoves] = useState<string[]>([])
  const [answer, setAnswer] = useState<Answer | null>(null),
    [busy, setBusy] = useState(false),
    [note, status] = useState(''),
    [file, setFile] = useState<File>()
  const [theme, setTheme] = useState(''),
    [min, setMin] = useState(''),
    [max, setMax] = useState(''),
    [ignore, setIgnore] = useState(false),
    [brake, setBrake] = useState(false),
    [waiting, setWaiting] = useState(false)
  const [setId, setSetId] = useState(''),
    [size, setSize] = useState(10),
    [setName, setSetName] = useState(''),
    [replay, setReplay] = useState<number | null>(null)
  const sets = useData<
    {
      id: number
      name: string
      size: number
      round: number
      last_seconds: number | null
    }[]
  >('/puzzles/sets')
  const params = new URLSearchParams({
    theme,
    ignore_quarantine: String(ignore),
    ...(min ? { min_rating: min } : {}),
    ...(max ? { max_rating: max } : {}),
    ...(setId ? { set_id: setId } : {}),
  }).toString()
  useEffect(() => {
    setWaiting(brake && !!puzzle)
    if (brake && puzzle) {
      const timer = setTimeout(() => setWaiting(false), 5000)
      return () => clearTimeout(timer)
    }
  }, [brake, puzzle])
  const generation = useRef(0),
    locked = useRef(false)
  async function next(filter = source) {
    const id = ++generation.current
    setReplay(null)
    setPuzzle(null)
    setAnswer(null)
    setMoves([])
    try {
      const p = await api<Puzzle | null>(
        '/puzzles/next?' + params + '&source=' + filter,
      )
      if (id !== generation.current) return
      setPuzzle(p)
      setFen(p?.fen || '')
    } catch (e) {
      if (id === generation.current) status(message(e))
    }
  }
  useEffect(() => {
    void next(source)
    return () => {
      generation.current++
    }
  }, [source, params])
  async function submit(uci: string) {
    if (!puzzle || waiting || locked.current || answer?.finished) return
    locked.current = true
    setBusy(true)
    try {
      const line = [...moves, uci],
        res = await api<Answer>('/puzzles/' + puzzle.id + '/attempt', 'POST', {
          moves: line,
          ignore_quarantine: ignore,
          set_id: setId ? Number(setId) : null,
          round: puzzle.round,
        })
      const g = new Chess(fen)
      push(g, uci)
      if (res.reply) {
        push(g, res.reply)
        line.push(res.reply)
      }
      setMoves(line)
      setFen(g.fen())
      setAnswer(res)
      if (setId && res.finished) sets.refresh()
      status('')
    } catch (e) {
      status(message(e))
    } finally {
      locked.current = false
      setBusy(false)
    }
  }
  async function load(personal: boolean) {
    setBusy(true)
    try {
      const r = await api<{
        added: number
        duplicates?: number
        skipped?: number
      }>(
        personal ? '/puzzles/personal' : '/puzzles/import',
        'POST',
        personal ? undefined : file,
      )
      status(
        'Добавлено задач: ' +
          r.added +
          (r.duplicates !== undefined
            ? ' · Дубликатов: ' + r.duplicates + ' · Пропущено: ' + r.skipped
            : ''),
      )
      await next()
    } catch (e) {
      status(message(e))
    } finally {
      setBusy(false)
    }
  }
  const context = {
    label: 'Текущая задача',
    url:
      '/coach/context/puzzle/' +
      puzzle?.id +
      '?played=' +
      encodeURIComponent(moves.join(' ')),
    preset: 'training',
  }
  useCoachSources(puzzle ? [context] : [])
  let replayFen = fen
  const refutation = answer?.played_uci
    ? [answer.played_uci, ...answer.refutation_pv]
    : []
  if (replay !== null && puzzle) {
    const b = new Chess(puzzle.fen)
    refutation.slice(0, replay).forEach((m) => push(b, m))
    replayFen = b.fen()
  }
  return (
    <>
      <Header
        title="Тренировка"
        description="Решайте позиции на доске. Интервалы повторений рассчитывает FSRS."
        action={
          <select
            disabled={busy}
            aria-label="Источник задач"
            value={source}
            onChange={(e) => setSource(e.target.value)}
          >
            <option value="">Все задачи</option>
            <option value="coach">ИИ-тренер</option>
            <option value="personal">Свои ошибки</option>
            <option value="lichess">Lichess</option>
          </select>
        }
      />
      {puzzle && (
        <button onClick={() => askCoach(context)}>
          Спросить ИИ по этой задаче
        </button>
      )}
      <Focus />
      <section className="panel toolbar">
        <a className="btn" href="#sparring">
          Эндшпили и спарринг
        </a>
        <label>
          Тема{' '}
          <input
            value={theme}
            disabled={busy || !!setId}
            onChange={(e) => setTheme(e.target.value)}
          />
        </label>
        <label>
          Рейтинг от{' '}
          <input
            type="number"
            value={min}
            disabled={busy || !!setId}
            onChange={(e) => setMin(e.target.value)}
          />
        </label>
        <label>
          до{' '}
          <input
            type="number"
            value={max}
            disabled={busy || !!setId}
            onChange={(e) => setMax(e.target.value)}
          />
        </label>
        <label>
          <input
            type="checkbox"
            checked={ignore}
            disabled={busy}
            onChange={(e) => setIgnore(e.target.checked)}
          />{' '}
          Включить карантинные задачи
        </label>
        <label>
          <input
            type="checkbox"
            checked={brake}
            onChange={(e) => setBrake(e.target.checked)}
          />{' '}
          Пауза 5 секунд
        </label>
      </section>
      <div className="workbench">
        <section className="panel">
          {puzzle ? (
            <>
              <div className="spread">
                <h2>Задача №{puzzle.id}</h2>
                <small>
                  {new Chess(puzzle.fen).turn() === 'w'
                    ? 'Играйте белыми'
                    : 'Играйте чёрными'}
                </small>
              </div>
              {waiting && (
                <Notice text="Шахи · Взятия · Нападения · Что освобождается?" />
              )}
              {puzzle.prompt && <p>{puzzle.prompt}</p>}
              {puzzle.round && (
                <p>
                  Круг {puzzle.round} · задача {(puzzle.cursor ?? 0) + 1} из{' '}
                  {puzzle.size}
                </p>
              )}
              <ChessBoard
                fen={replayFen}
                side={new Chess(puzzle.fen).turn() === 'w' ? 'white' : 'black'}
                onMove={
                  !waiting && !answer?.finished && !busy ? submit : undefined
                }
                last={moves.at(-1)}
              />
              <small>
                {puzzle.rating ? 'Рейтинг ' + puzzle.rating + ' · ' : ''}
                {themeNames(puzzle.themes)}
              </small>
              {answer && (
                <div className="notice">
                  <strong>
                    {answer.finished
                      ? answer.correct
                        ? 'Решено'
                        : 'Ошибка'
                      : 'Верно. Найдите следующий ход.'}
                  </strong>
                  {answer.explanation && <p>{answer.explanation}</p>}
                  {refutation.length > 0 && (
                    <div>
                      <button onClick={() => setReplay(0)}>
                        Как соперник наказал мой старый ход
                      </button>
                      {replay !== null && (
                        <div className="toolbar">
                          <button
                            disabled={!replay}
                            onClick={() => setReplay(replay - 1)}
                          >
                            Назад
                          </button>
                          <small>
                            {replay}/{refutation.length}
                          </small>
                          <button
                            disabled={replay >= refutation.length}
                            onClick={() => setReplay(replay + 1)}
                          >
                            Вперёд
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                  {answer.solution && <p>{answer.solution}</p>}
                  {answer.due && (
                    <small>
                      Следующее повторение:{' '}
                      {new Date(answer.due).toLocaleString('ru-RU')}
                    </small>
                  )}
                </div>
              )}
            </>
          ) : (
            <Empty title="Сейчас нет задач для повторения">
              Добавьте позиции из своих партий или импортируйте базу Lichess.
            </Empty>
          )}
          <button disabled={busy} onClick={() => next()}>
            <Crosshair size={16} />
            {answer?.finished ? 'Следующая задача' : 'Обновить очередь'}
          </button>
        </section>
        <aside className="stack">
          <section className="panel form">
            <h2>Метод дятла</h2>
            <label>
              Подборка
              <select
                value={setId}
                disabled={busy}
                onChange={(e) => setSetId(e.target.value)}
              >
                <option value="">Обычная очередь FSRS</option>
                {sets.data?.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} · круг {s.round}
                    {s.last_seconds !== null
                      ? ' · предыдущий ' + Math.round(s.last_seconds) + ' с'
                      : ''}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Название нового набора
              <input
                value={setName}
                onChange={(e) => setSetName(e.target.value)}
              />
            </label>
            <label>
              Число задач
              <input
                type="number"
                min="1"
                max="500"
                value={size}
                onChange={(e) => setSize(Number(e.target.value))}
              />
            </label>
            <button
              disabled={busy || !setName.trim()}
              onClick={async () => {
                try {
                  const result = await api<{ id: number }>(
                    '/puzzles/sets',
                    'POST',
                    {
                      name: setName,
                      count: size,
                      source,
                      theme,
                      min_rating: min ? Number(min) : null,
                      max_rating: max ? Number(max) : null,
                      ignore_quarantine: ignore,
                    },
                  )
                  sets.refresh()
                  setSetId(String(result.id))
                } catch (e) {
                  status(message(e))
                }
              }}
            >
              Создать фиксированный набор
            </button>
          </section>
          <section className="panel form">
            <h2>Свои ошибки</h2>
            <p>
              Создать задачи из ошибок и зевков игрока, указанного в настройках.
            </p>
            <button disabled={busy} onClick={() => load(true)}>
              Добавить из разобранных партий
            </button>
          </section>
          <section className="panel form">
            <h2>Задачи Lichess</h2>
            <label>
              Распакованный файл CSV
              <input
                type="file"
                accept=".csv"
                onChange={(e) => setFile(e.target.files?.[0])}
              />
            </label>
            <button disabled={!file || busy} onClick={() => load(false)}>
              Импортировать задачи
            </button>
          </section>
          <Notice text={busy ? 'Обработка…' : note} />
        </aside>
      </div>
    </>
  )
}
