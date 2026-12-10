import { useState } from 'react'
import { ArrowLeftRight, Scale } from 'lucide-react'
import { api, message, useData } from '../../api/client'
import { ChessBoard } from '../../components/ChessBoard'
import { Empty, Loading, Notice } from '../../components/ui'
import type { Side } from '../../types'
import { PersonalGenerator, sourceName } from './shared'

interface ExchangeCard {
  id: number
  fen: string
  side: Side
  candidate_move_uci: string
  candidate_move_san: string
  themes: string[]
  source: string
}
interface ExchangeAnswer {
  correct: boolean
  decision_correct: boolean
  move_correct: boolean
  should_exchange: boolean
  best_moves_uci: string[]
  explanation_md: string
}
interface Evaluation {
  candidate: { move: string; cp: number; mate: number | null; line: string }
  best: { move: string; cp: number; mate: number | null; line: string }
}

export function Exchanges( {cardId,onResult}: {cardId?:number;onResult?:()=>void} = {} ) {
  const cards = useData<ExchangeCard[]>('/training/exchanges' + (cardId ? '?card_id='+cardId : ''))
  const [index, setIndex] = useState(0)
  const [decision, setDecision] = useState<boolean | null>(null)
  const [answer, setAnswer] = useState<ExchangeAnswer | null>(null)
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const count = cards.data?.length ?? 0
  const card = cards.data?.[index % (count || 1)]

  function reset(next = false) {
    if (next && cards.data?.length) setIndex((value) => value + 1)
    setDecision(null)
    setAnswer(null)
    setEvaluation(null)
    setNote('')
  }

  async function submit(move: string) {
    if (!card || decision === null || busy) return
    setBusy(true)
    try {
      const result = await api<ExchangeAnswer>(`/training/exchanges/${card.id}/attempt`, 'POST', { exchange: decision, move })
      setAnswer(result)
      onResult?.()
    } catch (error) {
      setNote(message(error))
    } finally {
      setBusy(false)
    }
  }

  if (!card) return <div className="panel"><Loading error={cards.error} /></div>
  return (
    <div className="training-workspace">
      <section className="panel training-board-panel">
        <div className="spread"><div><h2>Решение о размене</h2><small>{sourceName(card.source)} · карточка {index % count + 1}/{count}</small></div><ArrowLeftRight size={22} /></div>
        <p>Сначала оцените предложенный размен <strong className="notation">{card.candidate_move_san}</strong>, затем сделайте сильнейший ход на доске.</p>
        <ChessBoard fen={card.fen} side={card.side} hint={card.candidate_move_uci} onMove={decision !== null && !answer && !busy ? submit : undefined} />
        <div className="decision-row" aria-label="Решение о размене">
          <button aria-pressed={decision === true} disabled={!!answer} onClick={() => setDecision(true)}>Размен выгоден</button>
          <button aria-pressed={decision === false} disabled={!!answer} onClick={() => setDecision(false)}>Размен невыгоден</button>
        </div>
        {decision !== null && !answer && <Notice text="Решение зафиксировано. Теперь найдите лучший ход." />}
        {answer && (
          <div className="notice" role="status">
            <strong>{answer.correct ? 'Оба решения верны' : 'Есть над чем поработать'}</strong>
            <p>Решение о размене: {answer.decision_correct ? 'верно' : 'неверно'} · лучший ход: {answer.move_correct ? 'верно' : 'неверно'}.</p>
            <p>{answer.explanation_md}</p>
            <small>Правильный ответ: {answer.should_exchange ? 'разменять' : 'не разменять'} · {answer.best_moves_uci.join(', ')}</small>
          </div>
        )}
        {evaluation && (
          <div className="engine-comparison">
            {(['candidate', 'best'] as const).map((key) => <div key={key}><strong>{key === 'candidate' ? 'Ваш размен' : 'Лучший ход'}</strong><span>{evaluation[key].mate !== null ? `мат в ${Math.abs(evaluation[key].mate!)}` : `${(evaluation[key].cp / 100).toFixed(2)} пешки`}</span><p className="notation">{evaluation[key].line}</p></div>)}
          </div>
        )}
        <div className="toolbar">
          {answer && <button disabled={busy} onClick={async () => {
            setBusy(true)
            try { setEvaluation(await api<Evaluation>(`/training/exchanges/${card.id}/evaluate`, 'POST')) }
            catch (error) { setNote(message(error)) }
            finally { setBusy(false) }
          }}><Scale size={16} /> Сравнить со Stockfish</button>}
          {!cardId && <button className="primary" onClick={() => reset(true)}>Следующая карточка</button>}
        </div>
        <Notice text={note} />
      </section>
      <aside className="stack">
        <section className="panel"><h2>Два шага вместо одного</h2><p>Оценка размена отделяется от поиска хода. Так видно, что именно пошло не так: стратегическое решение или расчёт.</p></section>
        <section className="panel"><h2>Личные размены</h2><p>Генератор берёт позиции с меткой плохого размена из завершённых разборов партий.</p><PersonalGenerator onDone={() => { cards.refresh(); reset() }} /></section>
      </aside>
    </div>
  )
}
