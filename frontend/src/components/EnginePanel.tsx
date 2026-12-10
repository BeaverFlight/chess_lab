import { useEffect, useState } from 'react'
import { Cpu } from 'lucide-react'
import type { Live } from '../types'
import { Notice } from './ui'
export function score(cp: number | null, mate: number | null = null) {
  return mate !== null
    ? ((cp ?? 0) < 0 ? '−' : '') + 'M' + Math.abs(mate)
    : cp === null
      ? '—'
      : (cp > 0 ? '+' : '') + (cp / 100).toFixed(2)
}
export function EvalBar({ cp }: { cp: number | null }) {
  const pct = cp === null ? 50 : 100 / (1 + Math.exp(-0.00368208 * cp))
  return (
    <div className="eval-bar" title="Оценка позиции с точки зрения белых">
      <span style={{ height: pct + '%' }} />
    </div>
  )
}
export function EnginePanel({
  fen,
  depth,
  onEval,
  startFen,
  history,
}: {
  fen: string
  depth: number
  startFen: string
  history: string
  onEval: (v: Live | null) => void
}) {
  const [threat, setThreat] = useState(false)
  const [enabled, setEnabled] = useState(false)
  const [info, setInfo] = useState<Live | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    setInfo(null)
    setError('')
    onEval(null)
    if (!enabled) return
    const stream = new EventSource(
      '/api/engine/live?' +
        new URLSearchParams({
          fen,
          start_fen: startFen,
          moves: history,
          show_threat: String(threat),
          depth: String(depth),
        }),
    )
    stream.onmessage = (e) => {
      const value = JSON.parse(e.data)
      if (value.error) {
        setError(value.error)
        stream.close()
      } else if (value.end) stream.close()
      else {
        setInfo(value)
        onEval(value)
      }
    }
    stream.onerror = () => {
      setError('Поток оценки прерван. Включите движок повторно.')
      stream.close()
    }
    return () => stream.close()
  }, [fen, depth, enabled, onEval, startFen, history, threat])
  return (
    <section className="panel engine">
      <div className="spread">
        <h3>
          <Cpu size={18} /> Движок UCI
        </h3>
        <button
          className={'switch ' + (enabled ? 'on' : '')}
          role="switch"
          aria-checked={enabled}
          aria-label="Живая оценка"
          onClick={() => setEnabled((v) => !v)}
        >
          <i />
        </button>
      </div>
      <label>
        <input
          type="checkbox"
          checked={threat}
          onChange={(e) => setThreat(e.target.checked)}
        />{' '}
        Радар угроз
      </label>
      <Notice text={error} />
      {info ? (
        <>
          <b className="mint">{score(info.cp, info.mate)}</b>{' '}
          <small>Глубина {info.depth}</small>
          {info.top_lines?.map((line, i) => (
            <p key={i} className="notation">
              {score(line.cp, line.mate)} · {line.san}
            </p>
          ))}
        </>
      ) : (
        <small>{enabled ? 'Ожидание оценки…' : 'Живая оценка выключена'}</small>
      )}
    </section>
  )
}
