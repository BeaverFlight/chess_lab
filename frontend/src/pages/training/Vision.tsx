import { useEffect, useState } from 'react'
import { Eye, EyeOff, Grid3X3, RotateCcw } from 'lucide-react'
import { api, message, useData } from '../../api/client'
import { ChessBoard } from '../../components/ChessBoard'
import { Loading, Notice } from '../../components/ui'
import type { BoardMark, Puzzle, Side } from '../../types'
import { seconds } from './shared'

const FILES = 'abcdefgh'
const SPRINT_SECONDS = 30
const ALL_SQUARES = Array.from({ length: 64 }, (_, index) => FILES[index % 8] + (8 - Math.floor(index / 8)))
const randomSquare = () => ALL_SQUARES[Math.floor(Math.random() * ALL_SQUARES.length)]

function Coordinates() {
  const scores = useData<{ id: number; score: number; accuracy: number; duration: number; created: string }[]>('/training/vision/scores?mode=coordinates')
  const [target, setTarget] = useState(randomSquare)
  const [orientation, setOrientation] = useState<Side>('white')
  const [running, setRunning] = useState(false)
  const [started, setStarted] = useState(false)
  const [time, setTime] = useState(SPRINT_SECONDS)
  const [showCoordinates, setShowCoordinates] = useState(false)
  const [correct, setCorrect] = useState(0)
  const [total, setTotal] = useState(0)
  const [saved, setSaved] = useState(false)
  const [note, setNote] = useState('')

  useEffect(() => {
    if (!running || time <= 0) return
    const timer = window.setTimeout(() => setTime((value) => value - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [running, time])
  useEffect(() => {
    if (running && time === 0) setRunning(false)
  }, [running, time])
  useEffect(() => {
    if (!started || running || time !== 0 || saved) return
    setSaved(true)
    const accuracy = total ? Math.round(correct / total * 1000) / 10 : 0
    api('/training/vision/scores', 'POST', { mode: 'coordinates', score: correct, accuracy, duration: SPRINT_SECONDS })
      .then(() => { scores.refresh(); setNote(`Результат сохранён: ${correct} верных, точность ${accuracy}%`) })
      .catch((error) => setNote(message(error)))
  }, [started, running, time, saved, correct, total])

  function start() {
    setCorrect(0); setTotal(0); setTime(SPRINT_SECONDS); setSaved(false); setNote('')
    setTarget(randomSquare()); setOrientation(Math.random() > 0.5 ? 'white' : 'black')
    setStarted(true); setRunning(true)
  }
  function answer(square: string) {
    if (!running) return
    if (square === target) setCorrect((value) => value + 1)
    setTotal((value) => value + 1)
    setTarget(randomSquare())
    setOrientation(Math.random() > 0.5 ? 'white' : 'black')
  }
  const ordered = orientation === 'white' ? ALL_SQUARES : [...ALL_SQUARES].reverse()
  return (
    <div className="vision-grid">
      <section className="coordinate-stage">
        <div className="coordinate-stats"><span>Время <b>{time}</b></span><span>Верно <b>{correct}</b></span><span>Точность <b>{total ? Math.round(correct / total * 100) : 0}%</b></span></div>
        <div className="coordinate-target" aria-live="polite">{target}</div>
        <div className="coordinate-board" style={{ gridTemplateColumns: 'repeat(8,minmax(0,1fr))' }}>
          {ordered.map((square, index) => <button key={square} aria-label={`Поле ${square}`} className={(Math.floor(index / 8) + index) % 2 ? 'dark-square' : 'light-square'} onClick={() => answer(square)}>{showCoordinates && <span>{square}</span>}</button>)}
        </div>
        <div className="toolbar"><button className="primary" onClick={start}>{started ? 'Новый спринт' : `Старт · ${SPRINT_SECONDS} секунд`}</button>{running && <button onClick={() => setTime(0)}>Завершить</button>}<button aria-pressed={showCoordinates} onClick={() => setShowCoordinates((value) => !value)}>{showCoordinates ? <EyeOff size={16} /> : <Eye size={16} />} Подписи координат</button></div>
        <Notice text={note} />
      </section>
      <aside className="score-history"><h3>Последние спринты</h3>{scores.data?.length ? <><p>Рекорд: <strong>{Math.max(...scores.data.map((score) => score.score))}</strong> верных за {SPRINT_SECONDS} секунд</p>{scores.data.slice(0, 8).map((score) => <div className="stat-line" key={score.id}><span>{new Date(score.created).toLocaleDateString('ru-RU')}<small>{score.accuracy}% точности</small></span><strong>{score.score}</strong></div>)}</> : <p>Первый результат появится после спринта на {SPRINT_SECONDS} секунд.</p>}</aside>
    </div>
  )
}

interface CalculationAnswer {
  correct: boolean
  solution_uci: string[]
  solution: string
  explanation: string
}
function Calculation() {
  const puzzle = useData<Puzzle | null>('/training/vision/calculation')
  const [marks, setMarks] = useState<BoardMark[]>([])
  const [blind, setBlind] = useState(false)
  const [manual, setManual] = useState('')
  const [answer, setAnswer] = useState<CalculationAnswer | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  function reset() {
    setMarks([]); setManual(''); setAnswer(null); setNote('')
  }
  async function submit() {
    if (!puzzle.data) return
    const moves = manual.trim() ? manual.trim().split(/\s+/) : marks.filter((mark) => mark.dest).map((mark) => mark.orig + mark.dest)
    if (moves.length < 3 || moves.length > 4) {
      setNote('Запишите линию из 3–4 полуходов стрелками или в поле UCI.')
      return
    }
    setBusy(true)
    try {
      setAnswer(await api<CalculationAnswer>(`/training/vision/calculation/${String(puzzle.data.id).split(':')[1]}/attempt`, 'POST', { moves }))
      setNote('')
    } catch (error) { setNote(message(error)) }
    finally { setBusy(false) }
  }
  if (!puzzle.data) return <Loading error={puzzle.error} />
  return (
    <>
      <div className="spread"><div><h2>Слепой расчёт · 3–4 полухода</h2><small>Запомните позицию, скройте фигуры и постройте вариант.</small></div><button onClick={() => setBlind(!blind)}>{blind ? <Eye size={16} /> : <EyeOff size={16} />}{blind ? 'Показать' : 'Скрыть'} фигуры</button></div>
      <ChessBoard
        fen={puzzle.data.fen}
        side={ChessBoardSide(puzzle.data.fen)}
        blind={blind}
        marks={marks}
        numbered
        onDraw={(shapes) => setMarks(shapes.filter((shape) => shape.dest))}
        onArrow={(orig, dest) => { if (orig !== dest) setMarks((current) => [...current, { orig, dest, brush: 'green' }]) }}
        hint={answer?.solution_uci[0]}
      />
      <p className="drawing-help">Нажмите последовательно начало и конец стрелки либо рисуйте правой кнопкой мыши. Номера показывают порядок полуходов.</p>
      <div className="calculation-line">{marks.filter((mark) => mark.dest).map((mark, index) => <span key={`${mark.orig}${mark.dest}${index}`}><b>{index + 1}</b>{mark.orig}{mark.dest}</span>)}</div>
      <label>Или введите линию UCI<input value={manual} placeholder="e2e4 e7e5 g1f3" onChange={(event) => setManual(event.target.value)} /></label>
      {answer && <div className="notice"><strong>{answer.correct ? 'Линия рассчитана точно' : 'Сверьте с эталонной линией'}</strong><p className="notation">{answer.solution}</p><p>{answer.explanation}</p></div>}
      <div className="toolbar"><button className="primary" disabled={busy || !!answer} onClick={submit}>Проверить расчёт</button><button disabled={!marks.length} onClick={() => setMarks([])}><RotateCcw size={15} /> Очистить стрелки</button><button onClick={() => { puzzle.refresh(); reset() }}>Новая позиция</button></div>
      <Notice text={note} />
    </>
  )
}

function newChessBoardSide(fen: string): Side {
  return fen.split(' ')[1] === 'w' ? 'white' : 'black'
}
const ChessBoardSide = newChessBoardSide

interface EvaluationCard { id: number; fen: string; side: Side; source: string }
interface EvaluationAnswer {
  correct: boolean
  estimate_correct: boolean
  actual: 'white' | 'equal' | 'black'
  cp: number
  mate: number | null
  best_line: string
  plan: string
  expected_factors: string[]
  explanation: string
}
const FACTORS = ['Материал', 'Безопасность короля', 'Активность фигур', 'Пешечная структура', 'Качество разменов', 'Инициатива']
export function Evaluation({cardId}:{cardId?:number}={}) {
  const cards = useData<EvaluationCard[]>('/training/vision/evaluations')
  const [index, setIndex] = useState(0)
  const [estimate, setEstimate] = useState('')
  const [factors, setFactors] = useState<string[]>([])
  const [plan, setPlan] = useState('')
  const [answer, setAnswer] = useState<EvaluationAnswer | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const card = cardId!==undefined ? cards.data?.find(c=>c.id===cardId) : cards.data?.[index % (cards.data.length || 1)]
  async function submit() {
    if (!card) return
    if (!estimate || !factors.length || plan.trim().length < 3) {
      setNote('Выберите оценку, один или два фактора и коротко запишите план.')
      return
    }
    setBusy(true)
    try {
      setAnswer(await api<EvaluationAnswer>(`/training/vision/evaluations/${card.id}/attempt`, 'POST', { estimate, factors, plan: plan.trim() }))
      setNote('')
    } catch (error) { setNote(message(error)) }
    finally { setBusy(false) }
  }
  if (!card) return <Loading error={cards.error} />
  return (
    <>
      <div className="spread"><div><h2>Оценка и план</h2><small>Сначала собственное решение, затем сверка со Stockfish.</small></div><Grid3X3 size={22} /></div>
      <ChessBoard fen={card.fen} side={card.side} />
      <div className="decision-row evaluation-choice">
        {[['white', 'Белые лучше'], ['equal', 'Равно'], ['black', 'Чёрные лучше']].map(([value, label]) => <button key={value} aria-pressed={estimate === value} disabled={!!answer} onClick={() => setEstimate(value)}>{label}</button>)}
      </div>
      <fieldset className="factor-picker" disabled={!!answer}><legend>Главные факторы · до двух</legend>{FACTORS.map((factor) => <label key={factor}><input type="checkbox" checked={factors.includes(factor)} onChange={() => {
        if (factors.includes(factor)) setFactors(factors.filter((item) => item !== factor))
        else if (factors.length < 2) setFactors([...factors, factor])
      }} />{factor}</label>)}</fieldset>
      <label>Ваш план<textarea rows={3} value={plan} disabled={!!answer} placeholder="Что делать дальше и почему?" onChange={(event) => setPlan(event.target.value)} /></label>
      {answer && <div className="notice"><strong>{answer.correct ? 'Оценка и ключевой фактор совпали' : 'Сравните с оценкой движка'}</strong><p>Stockfish: {answer.mate !== null ? `мат в ${Math.abs(answer.mate)}` : `${(answer.cp / 100).toFixed(2)} пешки`} · {answer.actual === 'white' ? 'белые лучше' : answer.actual === 'black' ? 'чёрные лучше' : 'равенство'}.</p><p>Эталонная линия: <span className="notation">{answer.best_line}</span></p><p>Ключевые факторы: {answer.expected_factors.join(' · ')}</p><p>{answer.explanation}</p><details><summary>Ваш записанный план</summary><p>{answer.plan}</p></details></div>}
      <div className="toolbar"><button className="primary" disabled={busy || !!answer} onClick={submit}>Сверить со Stockfish</button><button onClick={() => { setIndex((value) => value + 1); setEstimate(''); setFactors([]); setPlan(''); setAnswer(null); setNote('') }}>Следующая позиция</button></div>
      <Notice text={note} />
    </>
  )
}

export function Vision() {
  const [mode, setMode] = useState<'coordinates' | 'calculation' | 'evaluation'>('coordinates')
  return (
    <div className="training-workspace">
      <section className="panel training-board-panel">
        <div className="subtabs vision-tabs" role="tablist" aria-label="Тренировка видения доски">
          <button role="tab" aria-selected={mode === 'coordinates'} onClick={() => setMode('coordinates')}>Координаты</button>
          <button role="tab" aria-selected={mode === 'calculation'} onClick={() => setMode('calculation')}>Слепой расчёт</button>
          <button role="tab" aria-selected={mode === 'evaluation'} onClick={() => setMode('evaluation')}>Оценка и план</button>
        </div>
        {mode === 'coordinates' ? <Coordinates /> : mode === 'calculation' ? <Calculation /> : <Evaluation />}
      </section>
      <aside className="stack"><section className="panel"><h2>Видение без подсказок</h2><p>{mode === 'coordinates' ? 'Называйте поля кликом. Ориентация доски меняется после каждого ответа, а результат сохраняется локально.' : mode === 'calculation' ? 'Стрелки фиксируют порядок варианта. Для превращения пешки используйте текстовое поле UCI.' : 'Движок проверяет оценку и даёт эталонную линию. Ваш текстовый план сохраняется в ответе для самостоятельного сравнения.'}</p></section></aside>
    </div>
  )
}
