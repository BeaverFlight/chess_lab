import { useState } from 'react'
import { Chess } from 'chess.js'
import { api, message, useData } from '../api/client'
import { ChessBoard } from '../components/ChessBoard'
import { askCoach } from '../components/CoachDrawer'
import { Header, Loading, Notice } from '../components/ui'
import type { Side } from '../types'

type Lesson = {
  id: number
  title: string
  collection: string
  year?: number
  opening?: string
}
type Run = {
  run: string
  title: string
  side: Side
  positions: { fen: string; san: string; comment: string }[]
  stops: { ply: number; question: string; hint: string }[]
}
type Answer = {
  points: number
  score: number
  advance: boolean
  finished: boolean
  loss: number | null
  pv: string[]
  line: string
  master: string
  explanation: string
}

export default function MasterGames({initialId}:{initialId?:number}={}) {
  const catalog = useData<Lesson[]>('/master-games')
  const [book, setBook] = useState(''),
    [key, choose] = useState(0)
  const [run, setRun] = useState<Run>(),
    [ply, go] = useState(0),
    [cursor, setCursor] = useState(0)
  const [answer, feedback] = useState<Answer>(),
    [hint, showHint] = useState(false),
    [score, setScore] = useState(0)
  const [busy, working] = useState(false),
    [note, status] = useState(''),
    [savedPly, selectPly] = useState(0)
  const position = run?.positions[ply],
    stop = run?.stops[cursor]
  const waiting = !!stop && stop.ply === ply
  const finished =
    !!run && cursor === run.stops.length && ply === run.positions.length - 1
  async function act(task: () => Promise<void>) {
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
  function next() {
    if (waiting && !answer?.advance) return
    if (waiting) setCursor(cursor + 1)
    feedback(undefined)
    showHint(false)
    go(ply + 1)
  }
  function begin(id: number) {
    void act(async () => {
      const r = await api<Run>('/master-games/' + id + '/start', 'POST')
      choose(id)
      setRun(r)
      go(0)
      setCursor(0)
      setScore(0)
      feedback(undefined)
      showHint(false)
      selectPly(r.stops[0].ply)
    })
  }
  function guess(move: string) {
    if (!run) return
    void act(async () => {
      const r = await api<Answer>(
        '/master-games/runs/' + run.run + '/guess',
        'POST',
        { ply, move },
      )
      feedback(r)
      setScore(r.score)
    })
  }
  function collect(target: 'puzzle' | 'repertoire') {
    void act(async () => {
      const r = await api<{ id: number }>(
        `/master-games/${key}/collect?ply=${savedPly}&target=${target}`,
        'POST',
      )
      status(
        (target === 'puzzle' ? 'Задача' : 'Глава репертуара') +
          ' сохранена · №' +
          r.id,
      )
    })
  }
  const browse = catalog.data?.filter((g) => !book || g.collection === book).sort((a,b)=>Number(b.id===initialId)-Number(a.id===initialId))
  let fen = position?.fen
  if (finished && run) fen = run.positions[savedPly].fen
  if (fen && answer && !answer.points && answer.pv.length > 1) {
    const board = new Chess(fen)
    board.move(answer.pv[0])
    fen = board.fen()
  }
  const showingReply = !!answer && !answer.points && answer.pv.length > 1
  return (
    <>
      <Header
        title="Театр великих партий"
        description="Сыграйте за мастера и сравните свой расчёт с продолжением в партии."
      />
      {!run ? (
        <section className="panel form">
          <label>
            Подборка
            <select value={book} onChange={(e) => setBook(e.target.value)}>
              <option value="">Все подборки</option>
              {[...new Set(catalog.data?.map((g) => g.collection))].map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          {!browse ? (
            <Loading error={catalog.error} />
          ) : (
            browse.map((g) => (
              <button disabled={busy} key={g.id} onClick={() => begin(g.id)}>
                {g.id===initialId?'Из Атласа · ':''}{g.title} {g.year && ' · ' + g.year}{' '}
                <small>{g.opening || g.collection}</small>
              </button>
            ))
          )}
        </section>
      ) : (
        <div className="workbench">
          <ChessBoard
            fen={fen!}
            side={run.side}
            threat={showingReply ? answer?.pv[1] : undefined}
            onMove={
              waiting && !busy && !answer?.advance && !showingReply
                ? guess
                : undefined
            }
          />
          <section className="panel form">
            <h2>{run.title}</h2>
            <small>
              Полуход {ply}/{run.positions.length - 1} · Очки {score}/
              {run.stops.length * 3}
            </small>
            {!finished && position?.comment && <p>{position.comment}</p>}
            {waiting && (
              <>
                <h3>{stop.question}</h3>
                <button onClick={() => showHint(!hint)}>Подсказка</button>
                {hint && <p>{stop.hint}</p>}
              </>
            )}
            {answer && (
              <div className="notice">
                <strong>
                  {answer.points === 3
                    ? 'Ход мастера! +3'
                    : answer.points === 2
                      ? 'Сильная альтернатива! +2'
                      : 'Ход допускает опровержение'}
                </strong>
                {answer.master && <p>Ход мастера · {answer.master}</p>}
                <p>{answer.explanation}</p>
                {answer.loss !== null && (
                  <p>
                    Потеря {answer.loss} cp · {answer.line}
                  </p>
                )}
                {!answer.advance && (
                  <button onClick={() => feedback(undefined)}>
                    Вторая попытка
                  </button>
                )}
              </div>
            )}
            {!finished && (!waiting || answer?.advance) && (
              <button className="primary" onClick={next}>
                Далее →
              </button>
            )}
            {finished && (
              <>
                <h3>
                  Итог · {score} из {run.stops.length * 3}
                </h3>
                <label>
                  Сохранить позицию
                  <select
                    value={savedPly}
                    onChange={(e) => selectPly(Number(e.target.value))}
                  >
                    {run.stops.map((s) => (
                      <option key={s.ply} value={s.ply}>
                        Полуход {s.ply} · {s.question}
                      </option>
                    ))}
                  </select>
                </label>
                <button disabled={busy} onClick={() => collect('puzzle')}>
                  В задачи
                </button>
                <button disabled={busy} onClick={() => collect('repertoire')}>
                  В репертуар
                </button>
              </>
            )}
            <button
              onClick={() =>
                askCoach({
                  label: run.title,
                  url: '/coach/context/master/' + key,
                  preset: 'lesson',
                })
              }
            >
              Обсудить партию с ИИ
            </button>
            <button disabled={busy} onClick={() => setRun(undefined)}>
              К подборкам
            </button>
          </section>
        </div>
      )}
      <Notice text={busy ? 'Подготовка ответа…' : note} />
    </>
  )
}
