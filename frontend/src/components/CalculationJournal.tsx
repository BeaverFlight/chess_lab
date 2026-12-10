import { useState } from 'react'
import { Chess } from 'chess.js'
import { api, message, useData } from '../api/client'
import { ChessBoard } from './ChessBoard'
import { Loading, Notice } from './ui'
import type { Side } from '../types'

type Estimate = 'better' | 'equal' | 'worse'
const labels: Record<Estimate, string> = {
  better: 'У меня лучше',
  equal: 'Примерно равно',
  worse: 'У меня хуже',
}
const candidateLabels = {
  first: 'Первый выбор совпал с первой линией.',
  second: 'Первую линию вы рассматривали как запасной ход.',
  absent: 'Первого хода движка среди ваших кандидатов нет.',
}
interface Answer {
  candidate: string
  alternative: string | null
  reply: string | null
  estimate: Estimate
}
interface Feedback {
  candidate: string
  alternative: string | null
  prediction: string | null
  expected: string | null
  played: string
  best: string
  candidate_result: keyof typeof candidateLabels
  reply_match: boolean | null
  engine_line: string | null
  terminal: boolean
  cp: number
  mate: number | null
  estimate: Estimate
  estimate_match: boolean
}
interface Entry {
  fen: string
  side: Side
  players: string
  answer: Answer | null
  feedback: Feedback | null
}
type Stage = 'candidate' | 'alternative' | 'reply'

export function CalculationJournal({
  gameId,
  ply,
  close,
  backLabel = 'К отчёту',
}: {
  gameId: number
  ply: number
  backLabel?: string
  close: () => void
}) {
  const path = '/analytics/journal/' + gameId + '/' + ply
  const source = useData<Entry>(path)
  const [saved, setSaved] = useState<Entry>(),
    [stage, step] = useState<Stage>('candidate')
  const [first, choose] = useState(''),
    [alt, second] = useState(''),
    [reply, predict] = useState('')
  const [estimate, evaluate] = useState<Estimate | ''>(''),
    [busy, working] = useState(false),
    [note, status] = useState('')
  const data = saved || source.data
  if (!data)
    return (
      <section className="panel">
        <button onClick={close}>← {backLabel}</button>
        <Loading error={source.error} />
      </section>
    )
  const board = new Chess(data.fen),
    after = new Chess(data.fen)
  const firstSAN = first ? after.move(first).san : ''
  const terminal = !!first && after.isGameOver()
  const altSAN = alt ? new Chess(data.fen).move(alt).san : ''
  const replySAN = reply ? new Chess(after.fen()).move(reply).san : ''
  const feedback = data.feedback
  function move(uci: string) {
    status('')
    if (stage === 'candidate') {
      choose(uci)
      predict('')
      if (alt === uci) second('')
      step('reply')
    }
    if (stage === 'reply') predict(uci)
    if (stage === 'alternative') {
      if (first === uci) {
        status('Этот ход уже выбран первым.')
        return
      }
      second(uci)
      step('reply')
    }
  }
  async function submit() {
    working(true)
    status('')
    try {
      setSaved(
        await api<Entry>(path, 'POST', {
          candidate: first,
          alternative: alt || null,
          reply: reply || null,
          estimate,
        }),
      )
    } catch (e) {
      status(message(e))
    } finally {
      working(false)
    }
  }
  return (
    <>
      <div className="toolbar">
        <button onClick={close}>← {backLabel}</button>
        <strong>Журнал расчёта</strong>
      </div>
      <div className="workbench">
        <ChessBoard
          fen={feedback || stage !== 'reply' ? board.fen() : after.fen()}
          side={data.side}
          onMove={
            !feedback && !busy && !(stage === 'reply' && terminal)
              ? move
              : undefined
          }
        />
        <section className="panel form">
          <small>
            {data.players} · Полуход {ply}
          </small>
          {feedback ? (
            <>
              <h2>Разбор вашего расчёта</h2>
              <p>
                В партии сыграно <b>{feedback.played}</b>. Ваш выбор{' '}
                <b>{feedback.candidate}</b>
                {feedback.alternative && ' · запасной ' + feedback.alternative}.
              </p>
              <p>
                {candidateLabels[feedback.candidate_result]} Ход движка ·{' '}
                <b>{feedback.best}</b>.
              </p>
              <div>
                <strong>Ответ соперника</strong>
                <p>
                  {feedback.terminal
                    ? 'После вашего хода партия завершается.'
                    : feedback.reply_match === null
                      ? 'Для этого кандидата в сохранённом анализе нет ответа.'
                      : feedback.reply_match
                        ? 'Вы предвидели ответ из линии движка.'
                        : 'Вы ожидали ' +
                          feedback.prediction +
                          ', в линии движка — ' +
                          feedback.expected +
                          '.'}
                </p>
                {feedback.engine_line && (
                  <p className="notation">{feedback.engine_line}</p>
                )}
              </div>
              <p>
                Ваша оценка · {data.answer && labels[data.answer.estimate]}.
                Движок · {labels[feedback.estimate]} (
                {feedback.mate !== null
                  ? 'мат ' + feedback.mate
                  : (feedback.cp / 100).toFixed(2) + ' пешки'}
                ).
              </p>
              <a href={'#game/' + gameId + '/' + (ply - 1)}>
                Открыть полный разбор партии →
              </a>
            </>
          ) : (
            <>
              <h2>
                {stage === 'candidate'
                  ? 'Выберите свой ход на доске'
                  : stage === 'alternative'
                    ? 'Выберите запасной ход'
                    : terminal
                      ? 'Оцените исходную позицию'
                      : 'Предскажите ответ соперника на доске'}
              </h2>
              <div className="toolbar">
                <button disabled={busy} onClick={() => step('candidate')}>
                  {firstSAN ? 'Ваш ход · ' + firstSAN : 'Ваш ход'}
                </button>
                {first && (
                  <button disabled={busy} onClick={() => step('alternative')}>
                    {altSAN
                      ? 'Запасной · ' + altSAN
                      : 'Добавить второй кандидат'}
                  </button>
                )}
                {first && !terminal && (
                  <button disabled={busy} onClick={() => step('reply')}>
                    {replySAN ? 'Ответ · ' + replySAN : 'Ответ соперника'}
                  </button>
                )}
              </div>
              <label>
                Как вы оцениваете исходную позицию?
                <select
                  value={estimate}
                  onChange={(e) => evaluate(e.target.value as Estimate)}
                >
                  <option value="">Выберите оценку</option>
                  {Object.entries(labels).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <small>
                Граница перевеса — одна пешка с вашей стороны. Сохранится первый
                ответ.
              </small>
              <button
                className="primary"
                disabled={busy || !first || (!reply && !terminal) || !estimate}
                onClick={submit}
              >
                Сохранить и сверить с движком
              </button>
            </>
          )}
          <Notice text={note} />
        </section>
      </div>
    </>
  )
}
