import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { Move } from '../types'
export default function EvaluationChart({
  moves,
  current,
  choose,
}: {
  moves: Move[]
  current: number
  choose: (ply: number) => void
}) {
  const data = moves
    .filter((m) => m.cp !== null)
    .map((m) => ({
      ply: m.ply,
      san: m.san,
      value: Math.max(-10, Math.min(10, m.cp! / 100)),
      score:
        m.mate !== null
          ? (m.cp! < 0 ? '−' : '') + 'M' + Math.abs(m.mate)
          : (m.cp! / 100).toFixed(2),
    }))
  if (!data.length) return null
  return (
    <section className="panel">
      <h2>Оценка по ходу партии</h2>
      <div style={{ height: 150 }}>
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart
            data={data}
            onClick={(state) => {
              if (state?.activePayload?.length)
                choose(state.activePayload[0].payload.ply)
            }}
          >
            <CartesianGrid
              vertical={false}
              stroke="#364138"
              strokeDasharray="3 3"
            />
            <XAxis dataKey="ply" tick={{ fontSize: 11, fill: '#a5b0ab' }} />
            <YAxis
              width={28}
              domain={[-10, 10]}
              ticks={[-10, 0, 10]}
              tick={{ fontSize: 11, fill: '#a5b0ab' }}
            />
            <ReferenceLine y={0} stroke="#778477" />
            <ReferenceLine x={current} stroke="#c4d8b5" />
            <Tooltip
              contentStyle={{ background: '#232a27', borderColor: '#3d4842' }}
              labelFormatter={(v) => 'Полуход ' + v}
              formatter={(_, __, entry) => [
                entry.payload.score,
                entry.payload.san,
              ]}
            />
            <Area
              dataKey="value"
              type="linear"
              baseValue={0}
              stroke="#add78f"
              fill="#799569"
              fillOpacity={0.4}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <small>
        Оценка с точки зрения белых. Нажмите на график для перехода к ходу.
      </small>
    </section>
  )
}
