import { useEffect, useMemo, useState } from 'react'
import { Pause, Play, RefreshCw, SkipBack, SkipForward } from 'lucide-react'
import { Chess } from 'chess.js'
import { api, message } from '../../api/client'
import { ChessBoard } from '../../components/ChessBoard'
import { push } from '../../components/tree'
import { themeLabel } from '../../components/themes'
import { Notice } from '../../components/ui'

export const TRAINING_THEMES = [
  'hangingPiece',
  'defensiveMove',
  'quietMove',
  'discoveredAttack',
  'fork',
  'pin',
  'backRankMate',
  'mateIn2',
  'mateIn3',
  'endgame',
  'capturingDefender',
  'intermezzo',
]

export function ThemeFilter({
  value,
  onChange,
  disabled = false,
}: {
  value: string[]
  onChange: (themes: string[]) => void
  disabled?: boolean
}) {
  return (
    <details className="theme-filter">
      <summary>Темы · {value.length || 'все'}</summary>
      <div className="theme-filter-grid">
        {TRAINING_THEMES.map((theme) => (
          <label key={theme}>
            <input
              type="checkbox"
              checked={value.includes(theme)}
              disabled={disabled}
              onChange={() =>
                onChange(
                  value.includes(theme)
                    ? value.filter((item) => item !== theme)
                    : [...value, theme],
                )
              }
            />
            <span>{themeLabel(theme)}</span>
          </label>
        ))}
      </div>
    </details>
  )
}

export function PersonalGenerator({ onDone }: { onDone: () => void }) {
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  async function generate() {
    setBusy(true)
    try {
      const result = await api<Record<string, number>>('/training/personal/generate', 'POST')
      setNote(
        `Новые карточки: размены ${result.exchange} · зевки ${result.blunder} · профилактика ${result.prophylaxis}`,
      )
      onDone()
    } catch (error) {
      setNote(message(error))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="personal-generator">
      <button disabled={busy} onClick={generate}>
        <RefreshCw size={16} /> {busy ? 'Анализирую разборы…' : 'Создать из моих партий'}
      </button>
      <Notice text={note} />
    </div>
  )
}

export function AnimatedLine({
  fen,
  line,
  title = 'Опровержение',
}: {
  fen: string
  line: string[]
  title?: string
}) {
  const [index, setIndex] = useState(0)
  const [playing, setPlaying] = useState(true)
  const signature = line.join(' ')
  useEffect(() => {
    setIndex(0)
    setPlaying(true)
  }, [fen, signature])
  useEffect(() => {
    if (!playing || index >= line.length) return
    const timer = window.setTimeout(() => setIndex((value) => value + 1), 700)
    return () => window.clearTimeout(timer)
  }, [playing, index, line.length])
  const currentFen = useMemo(() => {
    const game = new Chess(fen)
    line.slice(0, index).forEach((move) => push(game, move))
    return game.fen()
  }, [fen, signature, index])
  if (!line.length) return null
  return (
    <div className="replay-box">
      <div className="spread">
        <strong>{title}</strong>
        <small>
          {index}/{line.length}
        </small>
      </div>
      <ChessBoard
        fen={currentFen}
        side={new Chess(fen).turn() === 'w' ? 'white' : 'black'}
        last={index ? line[index - 1] : undefined}
      />
      <div className="board-controls">
        <button aria-label="Предыдущий ход" disabled={!index} onClick={() => { setPlaying(false); setIndex(index - 1) }}>
          <SkipBack size={16} />
        </button>
        <button
          aria-label={playing ? 'Пауза' : 'Продолжить'}
          onClick={() => {
            if (index >= line.length) setIndex(0)
            setPlaying(!playing)
          }}
        >
          {playing ? <Pause size={16} /> : <Play size={16} />}
        </button>
        <button
          aria-label="Следующий ход"
          disabled={index >= line.length}
          onClick={() => { setPlaying(false); setIndex(index + 1) }}
        >
          <SkipForward size={16} />
        </button>
      </div>
    </div>
  )
}

export const sourceName = (source: string) =>
  ({ personal: 'Мои ошибки', coach: 'ИИ-тренер', starter: 'Стартовая библиотека', lichess: 'Lichess' })[source] ?? source

export const seconds = (value: number) =>
  `${Math.floor(value / 60)}:${String(Math.round(value % 60)).padStart(2, '0')}`
