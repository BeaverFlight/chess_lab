import { StopRule } from './BookStats'
import { useState } from 'react'
import { ChessBoard } from './ChessBoard'
import { position } from './tree'
import type { Branch, Side } from '../types'
import { Notice } from './ui'

export function RepertoireDrill({
  root,
  fen,
  side,
}: {
  root: Branch
  fen: string
  side: Side
}) {
  function auto(path: number[]) {
    const { node, game } = position(fen, root, path)
    const turn = game.turn() === 'w' ? 'white' : 'black'
    if (turn === side || !node.children.length) return path
    return [...path, Math.floor(Math.random() * node.children.length)]
  }
  const [path, setPath] = useState<number[]>(() => auto([])),
    [note, setNote] = useState('')
  const { node, game } = position(fen, root, path)
  function move(uci: string) {
    const index = node.children.findIndex((n) => n.uci === uci)
    if (
      index >= 0 &&
      (node.children[index].comment.includes('[STOP]') ||
        node.children[index].bad)
    ) {
      setNote(
        'В этой главе: ' +
          (node.children[index].comment || 'Избегайте этого хода'),
      )
      return
    }
    if (index < 0) {
      setNote('В этой главе записан другой ход. Попробуйте ещё раз.')
      return
    }
    setNote('Верно')
    setPath(auto([...path, index]))
  }
  const completed = !node.children.length
  return (
    <section className="panel form">
      <h2>Вспомните продолжение</h2>
      <ChessBoard
        fen={game.fen()}
        side={side}
        onMove={completed ? undefined : move}
        last={node.uci}
      />
      {note.startsWith('В этой главе') && (
        <StopRule comment={note.includes('[STOP]') ? note : node.comment} />
      )}
      <Notice text={completed ? 'Линия пройдена' : note} />
      <div className="toolbar">
        <button
          disabled={completed}
          onClick={() =>
            setNote(
              'Продолжения: ' + node.children.map((n) => n.san).join(', '),
            )
          }
        >
          Подсказка
        </button>
        <button
          onClick={() => {
            setPath(auto([]))
            setNote('')
          }}
        >
          Начать заново
        </button>
      </div>
    </section>
  )
}
