import { useState } from 'react'
import { api, message, useData } from '../api/client'
import { ChessBoard } from '../components/ChessBoard'
import { Header, Loading, Notice } from '../components/ui'
import type { Side } from '../types'
import { Tactics } from './training/Tactics'
import { Blunders, Prophylaxis } from './training/AttentionDrills'
import { Endgames } from './training/Endgames'
import { Exchanges } from './training/Exchanges'

export const dailyNames = {
  blunder: 'Проверка зевка',
  puzzle: 'Тактика',
  exchange: 'Размен',
  prophylaxis: 'Профилактика',
  endgame: 'Эндшпиль',
  repertoire: 'Репертуар',
}
type Item = {
  kind: keyof typeof dailyNames
  id: number
  done: boolean
  starter?: boolean
}
export type Playlist = {
  date: string
  items: Item[]
  streak: number
  completed: number
  total: number
}

function Repertoire({
  cardId,
  onResult,
}: {
  cardId: number
  onResult: () => void
}) {
  const card = useData<{ fen: string; side: Side }>(
    '/training/repertoire/' + cardId,
  )
  const [note, status] = useState(''),
    [busy, working] = useState(false),
    [finished, end] = useState(false)
  async function play(move: string) {
    working(true)
    try {
      const r = await api<{ correct: boolean; moves: string[] }>(
        '/training/repertoire/' + cardId + '?move=' + move,
        'POST',
      )
      status(
        (r.correct ? 'Верно. ' : 'Продолжения репертуара · ') +
          r.moves.join(', '),
      )
      end(true)
      onResult()
    } catch (e) {
      status(message(e))
    } finally {
      working(false)
    }
  }
  if (!card.data) return <Loading error={card.error} />
  return (
    <section className="panel training-board-panel">
      <h2>Вспомните продолжение репертуара</h2>
      <ChessBoard
        fen={card.data.fen}
        side={card.data.side}
        onMove={busy || finished ? undefined : play}
      />
      <Notice text={note} />
    </section>
  )
}
const trainers = {
  blunder: Blunders,
  puzzle: Tactics,
  exchange: Exchanges,
  prophylaxis: Prophylaxis,
  endgame: Endgames,
  repertoire: Repertoire,
}

export default function Daily() {
  const plan = useData<Playlist>('/training/daily-playlist'),
    [selected, choose] = useState<Item>()
  if (!plan.data) return <Loading error={plan.error} />
  const active = selected || plan.data.items.find((i) => !i.done)
  const Trainer = active && trainers[active.kind]
  const done =
    active &&
    plan.data.items.find((i) => i.kind === active.kind && i.id === active.id)
      ?.done
  return (
    <>
      <Header
        title="Тренировка дня"
        description="Проверка внимания, тактика, эндшпиль и повторение дебюта."
      />
      <section className="panel form">
        <h2>
          {plan.data.completed}/{plan.data.total} · Серия дней{' '}
          {plan.data.streak}
        </h2>
        <progress value={plan.data.completed} max={plan.data.total || 1} />
        {active && (
          <p>
            {dailyNames[active.kind]}
            {active.starter
              ? ' · по образцовым партиям, пока личный репертуар пуст'
              : ''}
          </p>
        )}
        {done && (
          <button className="primary" onClick={() => choose(undefined)}>
            Далее →
          </button>
        )}
      </section>
      {Trainer && active ? (
        <Trainer
          key={active.kind + active.id}
          cardId={active.id}
          onResult={() => {
            choose(active)
            plan.refresh()
          }}
        />
      ) : (
        <section className="panel">
          <h2>Тренировка завершена</h2>
          <a href="#dashboard">К обзору лаборатории</a>
        </section>
      )}
    </>
  )
}
