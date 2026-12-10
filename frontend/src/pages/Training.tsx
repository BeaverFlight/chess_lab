import { themeNames } from '../components/themes'
import { useEffect, useRef, useState } from 'react'
import { Chess } from 'chess.js'
import { Crosshair } from 'lucide-react'
import { api, message } from '../api/client'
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
  const generation = useRef(0),
    locked = useRef(false)
  async function next(filter = source) {
    const id = ++generation.current
    setPuzzle(null)
    setAnswer(null)
    setMoves([])
    try {
      const p = await api<Puzzle | null>('/puzzles/next?source=' + filter)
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
  }, [source])
  async function submit(uci: string) {
    if (!puzzle || locked.current || answer?.finished) return
    locked.current = true
    setBusy(true)
    try {
      const line = [...moves, uci],
        res = await api<Answer>('/puzzles/' + puzzle.id + '/attempt', 'POST', {
          moves: line,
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
            <option value="personal">Свои ошибки</option>
            <option value="lichess">Lichess</option>
          </select>
        }
      />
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
              <ChessBoard
                fen={fen}
                side={new Chess(puzzle.fen).turn() === 'w' ? 'white' : 'black'}
                onMove={!answer?.finished && !busy ? submit : undefined}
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
