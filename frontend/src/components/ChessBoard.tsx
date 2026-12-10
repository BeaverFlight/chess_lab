import {askCoach} from './CoachDrawer'
import { useData } from '../api/client'
import { useLayoutEffect, useMemo, useRef, useState, type MouseEvent } from 'react'
import { Chessground } from 'chessground'
import type { DrawShape } from 'chessground/draw'
import type { Api } from 'chessground/api'
import type { Key } from 'chessground/types'
import { Chess, SQUARES, type Square } from 'chess.js'
import 'chessground/assets/chessground.base.css'
import 'chessground/assets/chessground.brown.css'
import 'chessground/assets/chessground.cburnett.css'
import type { Side } from '../types'

interface Props {
  fen: string
  side?: Side
  onMove?: (uci: string) => void
  last?: string
  tension?: boolean
  threat?: string
  onDraw?: (shapes: { orig: string; dest?: string; brush: string }[]) => void
  marks?: { orig: string; dest?: string; brush: string }[]
  hint?: string
  moveFen?: string
  blind?: boolean
  numbered?: boolean
  onArrow?: (orig: string, dest: string) => void
}
export function ChessBoard({
  fen,
  side = 'white',
  onMove,
  last,
  tension = false,
  marks,
  onDraw,
  hint,
  threat,
  moveFen,
  blind = false,
  numbered = false,
  onArrow,
}: Props) {
  const host = useRef<HTMLDivElement>(null)
  const ground = useRef<Api>()
  const callback = useRef(onMove)
  const arrowOrigin = useRef<string>()
  const drawCallback = useRef(onDraw)
  drawCallback.current = onDraw
  callback.current = onMove
  const game = useMemo(() => new Chess(moveFen ?? fen), [fen, moveFen])
  const displayGame = useMemo(() => new Chess(fen), [fen])
  const [promotion, setPromotion] = useState('')
  useLayoutEffect(() => {
    ground.current = Chessground(host.current!, {
      fen,
      orientation: side,
      animation: { duration: 150 },
      disableContextMenu: true,
    })
    return () => {
      ground.current?.destroy()
    }
  }, [])
  useLayoutEffect(() => {
    setPromotion('')
    arrowOrigin.current = undefined
  }, [fen, side])
  useLayoutEffect(() => {
    const dests = new Map<Key, Key[]>()
    for (const move of game.moves({ verbose: true })) {
      const list = dests.get(move.from) ?? []
      list.push(move.to)
      dests.set(move.from, list)
    }
    const turn = game.turn() === 'w' ? 'white' : 'black'
    const shapes: DrawShape[] = tension
      ? SQUARES.filter(
          (s) =>
            game.get(s) &&
            game.isAttacked(s, game.get(s)!.color === 'w' ? 'b' : 'w'),
        ).map((s) => ({ orig: s, brush: 'red' }))
      : []
    const markShapes: DrawShape[] = (marks ?? []).map((m) => ({
      ...m,
      orig: m.orig as Key,
      dest: m.dest as Key | undefined,
    }))
    if (!numbered) shapes.push(...markShapes)
    if (threat)
      shapes.push({
        orig: threat.slice(0, 2) as Key,
        dest: threat.slice(2, 4) as Key,
        brush: 'red',
      })
    if (hint)
      shapes.push({
        orig: hint.slice(0, 2) as Key,
        dest: hint.slice(2, 4) as Key,
        brush: 'green',
      })
    ground.current?.set({
      fen,
      orientation: side,
      turnColor: turn,
      check: displayGame.isCheck()
        ? displayGame.turn() === 'w'
          ? 'white'
          : 'black'
        : false,
      viewOnly: !onMove,
      lastMove: last
        ? [last.slice(0, 2) as Key, last.slice(2, 4) as Key]
        : undefined,
      movable: {
        free: false,
        color: onMove ? turn : undefined,
        dests,
        showDests: true,
        events: {
          after: (from, to) => {
            // Chessground may internally place a queen or rook while waiting for React.
            ground.current?.set({
              fen,
              turnColor: turn,
              movable: { dests },
              lastMove: undefined,
            })
            if (game.get(from as Square)?.type === 'p' && /[18]/.test(to[1]))
              setPromotion(from + to)
            else callback.current?.(from + to)
          },
        },
      },
      drawable: {
        autoShapes: shapes,
        // Numbered exercises keep every arrow in Chessground's user-shape list.
        // Right-button drawing then reports the complete list instead of
        // replacing arrows previously entered with two clicks or taps.
        shapes: numbered ? markShapes : undefined,
        onChange: (drawn) =>
          drawCallback.current?.(
            drawn.map((s) => ({
              orig: s.orig,
              dest: s.dest,
              brush: s.brush || 'green',
            })),
          ),
      },
      premovable: { enabled: false },
    })
  }, [
    fen,
    side,
    game,
    displayGame,
    last,
    tension,
    hint,
    threat,
    JSON.stringify(marks),
    numbered,
    !!onMove,
  ])
  function clickSquare(event: MouseEvent<HTMLDivElement>) {
    if (!onArrow) return
    const rect = event.currentTarget.getBoundingClientRect()
    let file = Math.floor(((event.clientX - rect.left) / rect.width) * 8)
    let rank = Math.floor(((event.clientY - rect.top) / rect.height) * 8)
    file = Math.max(0, Math.min(7, file))
    rank = Math.max(0, Math.min(7, rank))
    if (side === 'black') {
      file = 7 - file
      rank = 7 - rank
    }
    const square = String.fromCharCode(97 + file) + (8 - rank)
    if (!arrowOrigin.current) {
      arrowOrigin.current = square
    } else {
      onArrow(arrowOrigin.current, square)
      arrowOrigin.current = undefined
    }
  }
  return (
    <div className={'board-shell' + (blind ? ' blind-pieces' : '')}>
      <div
        ref={host}
        className="board"
        role="img"
        aria-label="Шахматная доска"
        // A panel can move the board without resizing it between two clicks.
        onPointerDownCapture={() => ground.current?.state.dom.bounds.clear()}
        onClick={clickSquare}
      />
      {numbered &&
        marks
          ?.filter((mark) => mark.dest)
          .map((mark, index) => {
            let x = mark.dest!.charCodeAt(0) - 97
            let y = 8 - Number(mark.dest![1])
            if (side === 'black') {
              x = 7 - x
              y = 7 - y
            }
            return (
              <span
                className="arrow-number"
                key={`${mark.orig}-${mark.dest}-${index}`}
                style={{ left: (x + 0.68) * 12.5 + '%', top: (y + 0.05) * 12.5 + '%' }}
              >
                {index + 1}
              </span>
            )
          })}
      {location.hash.startsWith('#training') && <button className="position-coach" onClick={()=>askCoach({label:'Текущая позиция тренажёра',url:'/coach/context/position?fen='+encodeURIComponent(fen),preset:'training'})}>Спросить ИИ по позиции</button>}
      {tension && <Tension fen={fen} side={side} />}
      {promotion && (
        <div className="promotion">
          <strong>Превращение пешки</strong>
          {Object.entries({ q: 'Ферзь', r: 'Ладья', b: 'Слон', n: 'Конь' }).map(
            ([p, label]) => (
              <button
                key={p}
                onClick={() => {
                  setPromotion('')
                  callback.current?.(promotion + p)
                }}
              >
                {label}
              </button>
            ),
          )}
          <button onClick={() => setPromotion('')}>Отмена</button>
        </div>
      )}
    </div>
  )
}

function Tension({ fen, side }: { fen: string; side: Side }) {
  const { data } = useData<
    {
      square: string
      white: number
      black: number
      defender: Side | null
      white_attackers: string[]
      black_attackers: string[]
    }[]
  >('/engine/tension?fen=' + encodeURIComponent(fen))
  return (
    <div className="tension-layer">
      {data?.map((cell) => {
        let x = cell.square.charCodeAt(0) - 97,
          y = 8 - Number(cell.square[1])
        if (side === 'black') {
          x = 7 - x
          y = 7 - y
        }
        return (
          <small
            key={cell.square}
            style={{ left: x * 12.5 + '%', top: y * 12.5 + '%' }}
            title={
              'Белые: ' +
              cell.white_attackers.join(', ') +
              '; чёрные: ' +
              cell.black_attackers.join(', ')
            }
          >
            {cell.defender
              ? (cell.defender === 'white' ? cell.black : cell.white) +
                '⚔ / ' +
                (cell.defender === 'white' ? cell.white : cell.black) +
                '🛡'
              : cell.white + '♙ / ' + cell.black + '♟'}
          </small>
        )
      })}
    </div>
  )
}
