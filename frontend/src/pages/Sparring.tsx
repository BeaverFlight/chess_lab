import { askCoach } from '../components/CoachDrawer'
import { useState } from 'react'
import { api, useData, message } from '../api/client'
import { ChessBoard } from '../components/ChessBoard'
import { Header, Loading, Notice } from '../components/ui'
import type { Side } from '../types'
interface Position {
  id: number
  title: string
  fen: string
  side: Side
  goal: string
  hint: string
  wins: number
  target_wins: number
  move_limit: number
  bot_elo: number
}
interface Run {
  run_id: string
  fen: string
  ply: number
  status: string
  reply?: string
  effective_elo?: number
  bot_kind?: string
  engine_used?: string
  fallback_reason?: string | null
}
export function Sparring({ id }: { id?: string }) {
  const positions = useData<Position[]>('/sparring'),
    [chosen, setChosen] = useState(Number(id) || 0),
    [botKind,setBotKind]=useState<'stockfish'|'maia'>('stockfish'),
    [run, setRun] = useState<Run | null>(null),
    [busy, setBusy] = useState(false),
    [note, setNote] = useState('')
  const pos =
    positions.data?.find((p) => p.id === chosen) ?? positions.data?.[0]
  async function play(move?: string) {
    if (!pos || busy) return
    setBusy(true)
    try {
      const next = await api<Run>(
        '/sparring/' + pos.id + (move ? '/move' : '/start?bot_kind='+botKind),
        'POST',
        move && run ? { move, run_id: run.run_id, ply: run.ply } : undefined,
      )
      setRun(next)
      setNote('')
      if (next.status !== 'playing') positions.refresh()
    } catch (e) {
      setNote(message(e))
    } finally {
      setBusy(false)
    }
  }
  async function finish(coach:boolean) {
    if (!run) return
    setBusy(true)
    try {
      const g=await api<{id:number}>('/sparring/runs/'+run.run_id+'/save','POST')
      if (coach) askCoach({label:'Разбор спарринга',url:'/coach/context/game/'+g.id,preset:'game'})
      else {
        try {await api('/engine/jobs','POST',{ids:[g.id],only_unreviewed:true})}
        catch(e) {setNote('Партия №'+g.id+' сохранена. '+message(e));return}
        location.hash='game/'+g.id
      }
    } catch(e){setNote(message(e))} finally{setBusy(false)}
  }
  return (
    <>
      <Header
        title="Эндшпили и спарринг"
        description="Сыграйте позицию против Stockfish или человекоподобной Maia."
      />
      {!pos ? (
        <Loading error={positions.error} />
      ) : (
        <div className="workbench">
          <ChessBoard
            fen={run?.fen ?? pos.fen}
            side={pos.side}
            last={run?.reply}
            onMove={!busy && run?.status === 'playing' ? play : undefined}
          />
          <section className="panel form">
            <label>
              Позиция
              <select
                aria-label="Позиция"
                value={pos.id}
                disabled={busy}
                onChange={(e) => {
                  setChosen(Number(e.target.value))
                  setRun(null)
                  setNote('')
                }}
              >
                {positions.data?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
            </label>
            <label>Движок спарринга<select value={botKind} disabled={busy || run?.status==='playing'} onChange={e=>setBotKind(e.target.value as 'stockfish'|'maia')}><option value="stockfish">Stockfish / UCI</option><option value="maia">Maia (Lc0)</option></select></label>
            {run?.fallback_reason && <p> {run.engine_used==='stockfish'?'Запасной движок: ':''}{run.fallback_reason}</p>}
            <h2>
              {{
                practice: 'Разыграйте табию за 18 ходов',
                mate: 'Поставьте мат',
                draw: 'Удержите ничью',
                win: 'Реализуйте перевес',
              }[pos.goal] ?? pos.goal}
            </h2>
            <p>{pos.hint}</p>
            <small>
              Лимит: {pos.move_limit} своих ходов · Успехов: {pos.wins}/
              {pos.target_wins} · Движок: {run?.engine_used==='maia'?'Maia':run?.engine_used==='stockfish'?'Stockfish / UCI':botKind==='maia'?'Maia':'Stockfish / UCI'} · Уровень: {run?.engine_used==='maia'?'определяется весами':run?.effective_elo ?? (run?.reply ? 'уровень движка' : 'запрошено '+pos.bot_elo)}
            </small>
            <button disabled={busy} onClick={() => play()}>
              {run ? 'Начать заново' : 'Начать спарринг'}
            </button>
            {run && run.status !== 'playing' && <><p>Спарринг завершён · {run.ply} полуходов</p>
              <button disabled={busy} onClick={()=>finish(false)}>Сохранить спарринг как партию и разобрать</button>
              <button disabled={busy} onClick={()=>finish(true)}>Отправить в ИИ-тренер</button></>}
            <Notice
              text={
                busy
                  ? 'Движок рассчитывает ход…'
                  : note ||
                    (run?.status === 'won'
                      ? 'Цель достигнута'
                      : run?.status === 'lost'
                        ? 'Цель не достигнута'
                        : '')
              }
            />
          </section>
        </div>
      )}
    </>
  )
}
