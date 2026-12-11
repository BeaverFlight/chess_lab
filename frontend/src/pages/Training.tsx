import { useState } from 'react'
import { ArrowLeftRight, Crosshair, Crown, Eye, Repeat2, ShieldCheck } from 'lucide-react'
import { Focus } from '../components/Focus'
import { Header } from '../components/ui'
import { Tactics } from './training/Tactics'
import { Woodpecker } from './training/Woodpecker'
import { Endgames } from './training/Endgames'
import { Exchanges } from './training/Exchanges'
import { AttentionDrills } from './training/AttentionDrills'
import { Vision } from './training/Vision'

import { Arena } from './training/Arena'
const modes = [
  { id: 'arena', title: 'Спарринг', icon: ShieldCheck },
  { id: 'tactics', title: 'Тактика', icon: Crosshair },
  { id: 'woodpecker', title: 'Метод дятла', icon: Repeat2 },
  { id: 'endgames', title: 'Эндшпили', icon: Crown },
  { id: 'exchanges', title: 'Размены', icon: ArrowLeftRight },
  { id: 'attention', title: 'Зевки и профилактика', icon: ShieldCheck },
  { id: 'vision', title: 'Видение доски', icon: Eye },
] as const
type Mode = (typeof modes)[number]['id']

export default function Training({initialMode, theme}: {initialMode?: string; theme?: string}) {
  const [mode, setMode] = useState<Mode>(modes.some(m => m.id === initialMode) ? initialMode as Mode : 'tactics')
  return (
    <>
      <Header title="Тренировка" description="От личных ошибок до спарринга в вашем дебюте. Прогресс и сроки повторений хранятся локально." />
      <Focus />
      <nav className="training-modes" aria-label="Режимы тренировки">
        {modes.map(({ id, title, icon: Icon }) => (
          <button key={id} aria-pressed={mode === id} onClick={() => setMode(id)}>
            <Icon size={17} /><span>{title}</span>
          </button>
        ))}
      </nav>
      <div className="training-mode-content" key={mode}>
        {mode === 'arena' && <Arena />}
        {mode === 'tactics' && <Tactics initialTheme={theme} />}
        {mode === 'woodpecker' && <Woodpecker />}
        {mode === 'endgames' && <Endgames />}
        {mode === 'exchanges' && <Exchanges />}
        {mode === 'attention' && <AttentionDrills />}
        {mode === 'vision' && <Vision />}
      </div>
    </>
  )
}
