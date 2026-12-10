import { useState } from 'react'
import { Play, RotateCcw } from 'lucide-react'
import { api, message, useData } from '../../api/client'
import { ChessBoard } from '../../components/ChessBoard'
import { Empty, Loading, Notice } from '../../components/ui'
import type { Side } from '../../types'

interface Lesson {
  id: number
  category: string
  tier: number
  title: string
  description: string
  fen: string
  side: Side
  goal: 'mate' | 'draw' | 'win'
  move_limit: number
  hint: string
  target_wins: number
  wins: number
  attempts: number
}
interface EndgameRun {
  run_id: string
  fen: string
  ply: number
  status: 'playing' | 'won' | 'lost'
  reply?: string
  effective_elo?: number
  advantage_streak: number
  ideal_plan_md?: string
}

const goalNames = { mate: 'Поставьте мат', draw: 'Удержите ничью', win: 'Доведите перевес до +4 пешки' }

export function Endgames( {cardId,onResult}: {cardId?:number;onResult?:()=>void} = {} ) {
  const lessons = useData<Lesson[]>('/training/endgames')
  const [category, setCategory] = useState('')
  const [chosen, setChosen] = useState(cardId || 0)
  const [run, setRun] = useState<EndgameRun | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const categories = [...new Set(lessons.data?.map((lesson) => lesson.category))]
  const filtered = lessons.data?.filter((lesson) => !category || lesson.category === category)
  const position = filtered?.find((lesson) => lesson.id === chosen) ?? filtered?.[0]

  async function play(move?: string) {
    if (!position || busy) return
    setBusy(true)
    setNote('')
    try {
      const next = await api<EndgameRun>(
        `/training/endgames/${position.id}/${move ? 'move' : 'start'}`,
        'POST',
        move && run ? { move, run_id: run.run_id, ply: run.ply } : undefined,
      )
      setRun(next)
      if (next.status !== 'playing') {lessons.refresh();onResult?.()}
    } catch (error) {
      setNote(message(error))
    } finally {
      setBusy(false)
    }
  }

  if (!position) return <div className="panel"><Loading error={lessons.error} /></div>
  return (
    <div className="training-workspace">
      <section className="panel training-board-panel">
        <div className="spread">
          <div><h2>{position.title}</h2><small>{position.category} · уровень {position.tier}</small></div>
          <span className="rating-chip">{position.wins}/{position.target_wins} побед</span>
        </div>
        <ChessBoard
          fen={run?.fen ?? position.fen}
          side={position.side}
          last={run?.reply}
          onMove={!busy && run?.status === 'playing' ? play : undefined}
        />
        {run?.status === 'playing' && position.goal === 'win' && (
          <div className="advantage-meter"><span>Перевес удержан: {run.advantage_streak}/5 оценок</span><progress max={5} value={run.advantage_streak} /></div>
        )}
        {run?.ideal_plan_md && <div className="notice"><strong>Эталонный план</strong><p>{run.ideal_plan_md}</p></div>}
      </section>
      <aside className="stack">
        <section className="panel form">
          <label>Категория
            <select disabled={!!cardId} value={category} onChange={(event) => { setCategory(event.target.value); setRun(null) }}>
              <option value="">Все пять категорий</option>
              {categories.map((item) => <option key={item}>{item}</option>)}
            </select>
          </label>
          <label>Урок · {filtered?.length}
            <select disabled={!!cardId} value={position.id} onChange={(event) => { setChosen(Number(event.target.value)); setRun(null); setNote('') }}>
              {filtered?.map((lesson) => <option key={lesson.id} value={lesson.id}>{lesson.tier} · {lesson.title}</option>)}
            </select>
          </label>
          <h2>{goalNames[position.goal]}</h2>
          <p>{position.description}</p>
          <div className="lesson-hint"><strong>Подсказка</strong><p>{position.hint}</p></div>
          <small>Играете {position.side === 'white' ? 'белыми' : 'чёрными'} · лимит {position.move_limit} своих ходов · Stockfish {run?.effective_elo ?? 1500}</small>
          <button className="primary" disabled={busy} onClick={() => play()}>
            {run ? <RotateCcw size={16} /> : <Play size={16} />}{run ? 'Начать заново' : 'Начать против Stockfish'}
          </button>
          <Notice text={busy ? 'Stockfish оценивает позицию…' : note || (run?.status === 'won' ? 'Цель достигнута' : run?.status === 'lost' ? 'Цель не достигнута — попробуйте ещё раз' : '')} />
        </section>
        <section className="panel">
          <h2>Как засчитывается результат</h2>
          <p>Мат и ничья проверяются по правилам позиции. Для реализации перевеса оценка Stockfish должна оставаться не ниже +400 сантипешек пять проверок подряд.</p>
        </section>
      </aside>
    </div>
  )
}
