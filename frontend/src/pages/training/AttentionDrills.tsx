import { useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import { api, message, useData } from '../../api/client'
import { ChessBoard } from '../../components/ChessBoard'
import { Loading, Notice } from '../../components/ui'
import type { Side } from '../../types'
import { AnimatedLine, PersonalGenerator, sourceName } from './shared'

interface BlunderCard {
  id: number
  fen: string
  side: Side
  candidates: { uci: string; san: string }[]
  source: string
  source_game_id: number | null
}
interface BlunderAnswer {
  correct: boolean
  safe_move_uci: string
  refutation: string[]
  explanation: string
}

const candidateBrushes = ['blue', 'purple', 'yellow'] as const
const candidateColors = { blue: '#4f83d1', purple: '#a776c1', yellow: '#e0a42f' }

export function Blunders( {cardId,onResult}: {cardId?:number;onResult?:()=>void} = {} ) {
  const cards = useData<BlunderCard[]>('/training/blunders' + (cardId ? '?card_id='+cardId : ''))
  const [index, setIndex] = useState(0)
  const [answer, setAnswer] = useState<BlunderAnswer | null>(null)
  const [chosen, setChosen] = useState('')
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const card = cards.data?.[index % (cards.data.length || 1)]
  async function choose(move: string) {
    if (!card || busy) return
    setBusy(true)
    try {
      setAnswer(await api<BlunderAnswer>(`/training/blunders/${card.id}/attempt`, 'POST', { move }))
      setChosen(move)
      onResult?.()
      setNote('')
    } catch (error) { setNote(message(error)) }
    finally { setBusy(false) }
  }
  if (!card) return <Loading error={cards.error} />
  return (
    <>
      <div className="spread"><div><h2>Три хода — один безопасный</h2><small>{sourceName(card.source)}{card.source_game_id ? ` · партия №${card.source_game_id}` : ''}</small></div><span className="rating-chip">Проверка зевка</span></div>
      <ChessBoard
        fen={card.fen}
        side={card.side}
        marks={card.candidates.map((candidate, candidateIndex) => ({
          orig: candidate.uci.slice(0, 2),
          dest: candidate.uci.slice(2, 4),
          brush: candidateBrushes[candidateIndex],
        }))}
        hint={answer?.safe_move_uci}
      />
      <p className="candidate-help">Цвет связывает стрелку с кнопкой и не обозначает качество хода.</p>
      <div className="candidate-list">
        {card.candidates.map((candidate, candidateIndex) => {
          const brush = candidateBrushes[candidateIndex]
          return <button key={candidate.uci} disabled={busy || !!answer} onClick={() => choose(candidate.uci)} aria-label={`Кандидат ${candidateIndex + 1}: ${candidate.san}, ${brush}`}><span><i className="candidate-color" style={{ background: candidateColors[brush] }} />Кандидат {candidateIndex + 1}</span><strong>{candidate.san}</strong><small className="notation">{candidate.uci}</small></button>
        })}
      </div>
      {answer && <div className="notice"><strong>{answer.correct ? 'Позиция сохранена' : 'Этот ход наказывается'}</strong><p>{answer.explanation}</p></div>}
      {answer && !answer.correct && chosen && <AnimatedLine fen={card.fen} line={[chosen, ...answer.refutation]} title="Форсированное наказание" />}
      {!cardId && <button className="primary" onClick={() => { setIndex((value) => value + 1); setAnswer(null); setChosen(''); setNote('') }}>Следующая позиция</button>}
      <Notice text={note} />
      <section className="inline-generator"><h3>Карточки из моих партий</h3><PersonalGenerator onDone={cards.refresh} /></section>
    </>
  )
}

interface ProphylaxisCard {
  id: number
  fen: string
  side: Side
  source: string
  source_game_id: number | null
}
interface ThreatAnswer {
  correct: boolean
  step: number
  threat_uci?: string
  threat_san?: string
  threat_explanation?: string
  defense_moves_uci?: string[]
  defense_explanation?: string
}
const nullMoveFen = (fen: string) => {
  const parts = fen.split(' ')
  parts[1] = parts[1] === 'w' ? 'b' : 'w'
  parts[3] = '-'
  return parts.join(' ')
}

export function Prophylaxis( {cardId,onResult}: {cardId?:number;onResult?:()=>void} = {} ) {
  const cards = useData<ProphylaxisCard[]>('/training/prophylaxis' + (cardId ? '?card_id='+cardId : ''))
  const [index, setIndex] = useState(0)
  const [step, setStep] = useState(1)
  const [answer, setAnswer] = useState<ThreatAnswer | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const card = cards.data?.[index % (cards.data.length || 1)]
  async function submit(move: string) {
    if (!card || busy || step === 3) return
    setBusy(true)
    try {
      const result = await api<ThreatAnswer>(`/training/prophylaxis/${card.id}/attempt`, 'POST', { step, move })
      if (step === 1 && !result.correct) setNote('Это не главная угроза. Детали скрыты — попробуйте ещё раз.')
      else {
        setAnswer(result)
        setStep(result.step)
      if (result.step===3) onResult?.()
        setNote('')
      }
    } catch (error) { setNote(message(error)) }
    finally { setBusy(false) }
  }
  if (!card) return <Loading error={cards.error} />
  return (
    <>
      <div className="spread"><div><h2>{step === 1 ? 'Шаг 1. Найдите угрозу соперника' : step === 2 ? 'Шаг 2. Предупредите её' : 'Профилактика завершена'}</h2><small>{sourceName(card.source)}</small></div><ShieldCheck size={23} /></div>
      <p>{step === 1 ? 'Представьте, что вы передали ход. Сделайте на доске наиболее опасный ответ соперника.' : step === 2 ? 'Теперь сделайте ваш ход в исходной позиции так, чтобы угроза не сработала.' : 'Сравните найденную угрозу и способ защиты.'}</p>
      <ChessBoard
        fen={card.fen}
        moveFen={step === 1 ? nullMoveFen(card.fen) : undefined}
        side={card.side}
        threat={step >= 2 ? answer?.threat_uci : undefined}
        hint={step === 3 ? answer?.defense_moves_uci?.[0] : undefined}
        onMove={step < 3 && !busy ? submit : undefined}
      />
      {step >= 2 && answer?.threat_explanation && <div className="notice"><strong>Угроза: {answer.threat_san}</strong><p>{answer.threat_explanation}</p></div>}
      {step === 3 && answer && <div className="notice"><strong>{answer.correct ? 'Защита найдена' : 'Защита не найдена'}</strong><p>{answer.defense_explanation}</p><small>Допустимые ходы: {answer.defense_moves_uci?.join(', ')}</small></div>}
      {step === 3 && answer?.threat_uci && <AnimatedLine fen={nullMoveFen(card.fen)} line={[answer.threat_uci]} title="Что грозило после передачи хода" />}
      {!cardId && <button className="primary" onClick={() => { setIndex((value) => value + 1); setStep(1); setAnswer(null); setNote('') }}>Следующая позиция</button>}
      <Notice text={note} />
      <section className="inline-generator"><h3>Угрозы из моих атак</h3><PersonalGenerator onDone={cards.refresh} /></section>
    </>
  )
}

export function AttentionDrills() {
  const [mode, setMode] = useState<'blunders' | 'prophylaxis'>('blunders')
  return (
    <div className="training-workspace">
      <section className="panel training-board-panel">
        <div className="subtabs" role="tablist" aria-label="Тип внимательности">
          <button role="tab" aria-selected={mode === 'blunders'} onClick={() => setMode('blunders')}>Проверка зевка</button>
          <button role="tab" aria-selected={mode === 'prophylaxis'} onClick={() => setMode('prophylaxis')}>Два шага профилактики</button>
        </div>
        {mode === 'blunders' ? <Blunders /> : <Prophylaxis />}
      </section>
      <aside className="stack">
        <section className="panel"><h2>{mode === 'blunders' ? '30 стартовых карточек' : '25 стартовых карточек'}</h2><p>{mode === 'blunders' ? 'Не ищите красивый ход раньше безопасного. Сравните три кандидата и посмотрите анимированное опровержение ошибки.' : 'Сначала назовите угрозу без подсказки, затем найдите профилактический ход. Неверный ответ первого шага не раскрывает решение.'}</p></section>
      </aside>
    </div>
  )
}
