import { useEffect, useRef, useState } from 'react'
import { Chess } from 'chess.js'
import { Crosshair } from 'lucide-react'
import { api, message } from '../../api/client'
import { useCoachSources, askCoach } from '../../components/CoachDrawer'
import { ChessBoard } from '../../components/ChessBoard'
import { themeNames } from '../../components/themes'
import { push } from '../../components/tree'
import { Empty, Notice } from '../../components/ui'
import type { Answer, Puzzle } from '../../types'
import { LibraryDownload } from './LibraryDownload'
import { AnimatedLine, ThemeFilter, sourceName } from './shared'

interface RunAnswer extends Answer {
  run?: { seconds: number; accuracy: number }
}

function PersonalPuzzles({ onDone }: { onDone: () => void }) {
  const [file, setFile] = useState<File>()
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  async function load(personal: boolean) {
    setBusy(true)
    setNote('')
    try {
      const result = await api<{ added: number; duplicates?: number; skipped?: number }>(
        personal ? '/puzzles/personal' : '/puzzles/import',
        'POST',
        personal ? undefined : file,
      )
      setNote(
        `Добавлено задач: ${result.added}` +
          (result.duplicates !== undefined ? ` · дубликатов: ${result.duplicates} · пропущено: ${result.skipped}` : ''),
      )
      onDone()
    } catch (error) {
      setNote(message(error))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="panel form">
      <h2>Мои задачи</h2>
      <p>Создайте тактические позиции из ошибок и зевков в завершённых разборах.</p>
      <button disabled={busy} onClick={() => load(true)}>Добавить из разобранных партий</button>
      <label>Или импортируйте распакованный CSV
        <input type="file" accept=".csv" onChange={(event) => setFile(event.target.files?.[0])} />
      </label>
      <button disabled={!file || busy} onClick={() => load(false)}>Импортировать задачи</button>
      <Notice text={busy ? 'Обработка…' : note} />
    </section>
  )
}

export function Tactics({
  setId, cardId, puzzleRef, onResult, initialTheme,
  onRoundComplete,
}: {
  initialTheme?:string
  cardId?:number
  puzzleRef?:string
  onResult?:()=>void
  setId?: number
  onRoundComplete?: () => void
}) {
  const [source, setSource] = useState(setId ? '' : 'all')
  const [themes, setThemes] = useState<string[]>(initialTheme ? [initialTheme] : [])
  const [min, setMin] = useState(900)
  const [max, setMax] = useState(1750)
  const [ignore, setIgnore] = useState(false)
  const [brake, setBrake] = useState(true)
  const [puzzle, setPuzzle] = useState<Puzzle | null>(null)
  const [fen, setFen] = useState('')
  const [moves, setMoves] = useState<string[]>([])
  const [answer, setAnswer] = useState<RunAnswer | null>(null)
  const [showRefutation, setShowRefutation] = useState(false)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const [remaining, setRemaining] = useState(0)
  const generation = useRef(0)
  const locked = useRef(false)

  async function next() {
    const id = ++generation.current
    setPuzzle(null)
    setAnswer(null)
    setShowRefutation(false)
    setMoves([])
    setNote('')
    const params = new URLSearchParams()
    if (setId) params.set('set_id', String(setId))
    else {
      params.set('source', source)
      themes.forEach((theme) => params.append('themes', theme))
      params.set('min_rating', String(min))
      params.set('max_rating', String(max))
      params.set('ignore_quarantine', String(ignore))
    }
    setBusy(true)
    try {
      const nextPuzzle = await api<Puzzle | null>(puzzleRef ? '/atlas/puzzle/'+encodeURIComponent(puzzleRef) : cardId ? '/training/daily-puzzle/'+cardId : '/training/puzzles/next?' + params)
      if (id !== generation.current) return
      setPuzzle(nextPuzzle)
      setFen(nextPuzzle?.fen ?? '')
      if (!nextPuzzle) setNote('По этим фильтрам доступных задач нет. Измените условия или источник.')
    } catch (error) {
      if (id === generation.current) setNote(message(error))
    } finally {
      if (id === generation.current) setBusy(false)
    }
  }

  useEffect(() => {
    void next()
    return () => { generation.current++ }
  }, [setId, cardId, puzzleRef])

  useEffect(() => {
    if (!puzzle || !brake) {
      setRemaining(0)
      return
    }
    const deadline = Date.now() + 5000
    const update = () => setRemaining(Math.max(0, (deadline - Date.now()) / 1000))
    update()
    const timer = window.setInterval(() => {
      update()
      if (Date.now() >= deadline) window.clearInterval(timer)
    }, 100)
    return () => window.clearInterval(timer)
  }, [puzzle, brake])

  async function submit(uci: string) {
    if (!puzzle || remaining > 0 || locked.current || answer?.finished) return
    locked.current = true
    setBusy(true)
    try {
      const line = [...moves, uci]
      const result = await api<RunAnswer>(`/training/puzzles/${puzzle.id}/attempt`, 'POST', {
        moves: line,
        ignore_quarantine: ignore,
        set_id: setId ?? null,
        round: puzzle.round,
      })
      const game = new Chess(fen)
      push(game, uci)
      if (result.reply) {
        push(game, result.reply)
        line.push(result.reply)
      }
      setMoves(line)
      setFen(game.fen())
      setAnswer(result)
      if (result.finished) onResult?.()
      if (result.run) onRoundComplete?.()
    } catch (error) {
      setNote(message(error))
    } finally {
      locked.current = false
      setBusy(false)
    }
  }

  const context = {
    label: 'Текущая задача',
    url: '/coach/context/puzzle/' + puzzle?.id + '?played=' + encodeURIComponent(moves.join(' ')),
    preset: 'training',
  }
  useCoachSources(puzzle ? [context] : [])
  const refutation = answer?.played_uci ? [answer.played_uci, ...answer.refutation_pv] : []

  return (
    <div className="training-workspace">
      <section className="panel training-board-panel">
        {puzzle ? (
          <>
            <div className="spread">
              <div>
                <h2>{setId ? `Круг ${puzzle.round} · ${(puzzle.cursor ?? 0) + 1}/${puzzle.size}` : 'Найдите лучший ход'}</h2>
                <small>{new Chess(puzzle.fen).turn() === 'w' ? 'Ход белых' : 'Ход чёрных'} · {sourceName(puzzle.source)}</small>
              </div>
              {puzzle.rating && <span className="rating-chip">{puzzle.rating}</span>}
            </div>
            {remaining > 0 && (
              <div className="thinking-brake" role="status">
                <strong>{remaining.toFixed(1)}</strong>
                <span>Шахи · Взятия · Нападения · Что освобождается?</span>
                <progress max={5} value={5 - remaining} />
              </div>
            )}
            <ChessBoard
              fen={fen}
              side={new Chess(puzzle.fen).turn() === 'w' ? 'white' : 'black'}
              onMove={!remaining && !answer?.finished && !busy ? submit : undefined}
              last={moves.at(-1)}
            />
            <div className="board-caption">
              <small>{themeNames(puzzle.themes)}</small>
              <small>{puzzle.prompt}</small>
            </div>
            {answer && (
              <div className="notice" role="status">
                <strong>{answer.finished ? (answer.correct ? 'Решено точно' : 'Разберите ошибку') : 'Верно — продолжайте вариант'}</strong>
                {answer.solution && <p className="notation">{answer.solution}</p>}
                {answer.explanation && <p>{answer.explanation}</p>}
                {answer.run && <p>Круг завершён: {Math.round(answer.run.seconds)} с · точность {answer.run.accuracy}%</p>}
                {answer.due && <small>Следующее повторение: {new Date(answer.due).toLocaleString('ru-RU')}</small>}
              </div>
            )}
            {refutation.length > 0 && !showRefutation && (
              <button onClick={() => setShowRefutation(true)}>Показать, как соперник наказал мой ход из партии</button>
            )}
            {showRefutation && refutation.length > 0 && puzzle && (
              <AnimatedLine fen={puzzle.fen} line={refutation} title="Как наказывался ваш старый ход" />
            )}
            <div className="toolbar">
              {!cardId && !puzzleRef && <button className="primary" disabled={busy} onClick={next}>
                <Crosshair size={16} /> {answer?.finished || setId ? 'Следующая задача' : 'Другая задача'}
              </button>}
              {<button onClick={() => askCoach(context)}>Спросить ИИ</button>}
            </div>
          </>
        ) : (
          <Empty title={busy ? 'Подбираю позицию…' : 'Очередь пуста'}>
            {busy ? 'Проверяю фильтры и сроки повторений.' : 'Стартовая библиотека содержит 300 проверенных задач.'}
          </Empty>
        )}
        <Notice text={note} />
      </section>
      <aside className="stack">
        <section className="panel form">
          <h2>{setId ? 'Правило спокойного хода' : 'Фильтры очереди'}</h2>
          <label className="check-label">
            <input type="checkbox" checked={brake} onChange={(event) => setBrake(event.target.checked)} />
            Пауза 5 секунд перед решением
          </label>
          {!cardId && !setId && !puzzleRef && (
            <>
              <label>
                Источник
                <select value={source} onChange={(event) => setSource(event.target.value)}>
                  <option value="all">Вся библиотека и мои ошибки</option>
                  <option value="starter">300 стартовых задач</option>
                  <option value="lichess">Загруженные Lichess</option>
                  <option value="personal">Только мои ошибки</option>
                  <option value="coach">ИИ-тренер</option>
                </select>
              </label>
              <ThemeFilter value={themes} onChange={setThemes} />
              <div className="field-pair">
                <label>Рейтинг от<input type="number" value={min} onChange={(event) => setMin(Number(event.target.value))} /></label>
                <label>до<input type="number" value={max} onChange={(event) => setMax(Number(event.target.value))} /></label>
              </div>
              <label className="check-label">
                <input type="checkbox" checked={ignore} onChange={(event) => setIgnore(event.target.checked)} />
                Включить карантинные
              </label>
              <button disabled={busy} onClick={next}>Применить фильтры</button>
            </>
          )}
          {setId && <p>После каждого круга сохраняются время и точность. Очередь начинается с первой позиции набора.</p>}
        </section>
        {!cardId && !setId && !puzzleRef && <PersonalPuzzles onDone={next} />}
        {!cardId && !setId && !puzzleRef && <LibraryDownload />}
      </aside>
    </div>
  )
}
