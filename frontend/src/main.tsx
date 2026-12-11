import { CoachDrawer } from './components/CoachDrawer'
import { lazy, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  LayoutDashboard,
  Database,
  ChartNoAxesCombined,
  BookOpen,
  BookMarked,
  Crosshair,
  MessagesSquare,
  Settings as Cog,
  PanelLeftClose,
  PanelLeftOpen,
  ChevronRight,
  HardDrive,
  Menu,
} from 'lucide-react'
import Dashboard from './pages/Dashboard'
import { GamesList, ImportGames } from './pages/GamesList'
const AtlasPractice = lazy(() => import('./pages/AtlasPractice'))
const OpeningIntelligence = lazy(() => import('./pages/OpeningIntelligence'))
const Dna = lazy(() => import('./pages/Dna'))
const Cognitive = lazy(() => import('./pages/Cognitive'))
const Skills = lazy(() => import('./pages/Skills'))
const Atlas = lazy(() => import('./pages/Atlas'))
const Analytics = lazy(() => import('./pages/Analytics'))
import Settings from './pages/Settings'
import Library from './pages/Library'
import { Sparring } from './pages/Sparring'
const MasterGames = lazy(() => import('./pages/MasterGames'))
const Daily = lazy(() => import('./pages/Daily'))
const Training = lazy(() => import('./pages/Training'))
import Coach from './pages/Coach'
import { Example, GameBoard, StudyBoard, Sandbox } from './pages/Workbench'
import './styles.css'
const groups = [
  {
    label: 'ЛАБОРАТОРИЯ',
    items: [
      { id: 'dashboard', title: 'Обзор', icon: LayoutDashboard },
      { id: 'games', title: 'База партий', icon: Database },
      { id: 'analytics', title: 'Аналитика', icon: ChartNoAxesCombined },
      { id: 'atlas', title: 'Атлас и Учебник', icon: BookOpen },
      { id: 'dna', title: 'Chess DNA и Практика', icon: ChartNoAxesCombined },
      { id: 'skills', title: 'Карта навыков', icon: ChartNoAxesCombined },
    ],
  },
  {
    label: 'ПРАКТИКА',
    items: [
      { id: 'repertoire', title: 'Мой репертуар', icon: BookMarked },
      { id: 'studies', title: 'Книги и этюды', icon: BookOpen },
      { id: 'master-games', title: 'Партии мастеров', icon: BookOpen },
      { id: 'cognitive', title: 'Лаборатория мышления', icon: Crosshair },
      { id: 'training', title: 'Тренировка', icon: Crosshair },
      { id: 'coach', title: 'ИИ-тренер', icon: MessagesSquare },
    ],
  },
]
function App() {
  const [route, setRoute] = useState(location.hash.slice(1) || 'dashboard'),
    [compact, setCompact] = useState(false),
    [mobile, setMobile] = useState(false)
  useEffect(() => {
    const fn = () => {
      setRoute(location.hash.slice(1) || 'dashboard')
      setMobile(false)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', fn)
    return () => window.removeEventListener('hashchange', fn)
  }, [])
  const [page, id, ply] = route.split('/')
  const active =
    (
      {
        daily: 'training', sparring: 'training', 'atlas-training': 'training',
        game: 'games',
        import: 'games',
        chapter: 'studies',
        line: 'repertoire',
        example: 'studies',
        sandbox: 'studies',
      } as Record<string, string>
    )[page] || page
  const label =
    groups.flatMap((g) => g.items).find((i) => i.id === active)?.title ||
    'Настройки'
  let content
  switch (page) {
    case 'dashboard':
      content = <Dashboard />
      break
    case 'games':
      content = <GamesList />
      break
    case 'import':
      content = <ImportGames />
      break
    case 'game':
      content = <GameBoard id={id} ply={ply} />
      break
    case 'atlas-training':
      content = <AtlasPractice kind={id||''} card={ply ? decodeURIComponent(ply) : ''}/>
      break
    case 'atlas':
      content = <Atlas initialFen={id ? decodeURIComponent(id) : ''} />
      break
    case 'cognitive':
      content = <Cognitive />
      break
    case 'skills':
      content = <Skills />
      break
    case 'dna':
      content = <Dna />
      break
    case 'analytics':
      content = <Analytics />
      break
    case 'settings':
      content = <Settings />
      break
    case 'repertoire':
      content = <OpeningIntelligence />
      break
    case 'studies':
      content = <Library repertoire={false} />
      break
    case 'line':
    case 'chapter':
      content = <StudyBoard id={id} ply={ply} />
      break
    case 'example':
      content = <Example />
      break
    case 'sandbox':
      content = <Sandbox fen={id ? decodeURIComponent(id) : undefined} />
      break
    case 'sparring':
      content = <Sparring id={id} />
      break
    case 'master-games':
      content = <MasterGames initialId={id ? Number(id) : undefined} />
      break
    case 'daily':
      content = <Daily />
      break
    case 'training':
      content = <Training initialMode={id} theme={ply ? decodeURIComponent(ply) : undefined} />
      break
    case 'coach':
      content = <Coach gameId={id} />
      break
    default:
      content = (
        <div className="panel">
          <h2>Раздел не найден</h2>
          <a href="#dashboard">Вернуться к обзору</a>
        </div>
      )
  }
  return (
    <div
      className={
        'app ' + (compact ? 'compact ' : '') + (mobile ? 'mobile-open' : '')
      }
    >
      {mobile && (
        <button
          className="scrim"
          aria-label="Закрыть меню"
          onClick={() => setMobile(false)}
        />
      )}
      <aside className="sidebar">
        <a className="brand" href="#dashboard">
          <span className="brand-mark">♞</span>
          <span>
            Chess<span className="brand-light">Lab</span>
          </span>
        </a>
        <nav>
          {groups.map((g) => (
            <div className="nav-group" key={g.label}>
              <span className="nav-label">{g.label}</span>
              {g.items.map(({ id, title, icon: Icon }) => (
                <a
                  title={title}
                  aria-current={active === id ? 'page' : undefined}
                  key={id}
                  href={'#' + id}
                  className={active === id ? 'selected' : ''}
                >
                  <Icon size={18} />
                  <span>{title}</span>
                </a>
              ))}
            </div>
          ))}
        </nav>
        <a
          className={'settings-nav ' + (page === 'settings' ? 'selected' : '')}
          href="#settings"
          title="Настройки"
        >
          <Cog size={18} />
          <span>Настройки</span>
        </a>
      </aside>
      <div className="main">
        <div className="topbar">
          <button
            className="sidebar-toggle"
            aria-label="Свернуть меню"
            onClick={() => setCompact(!compact)}
          >
            {compact ? (
              <PanelLeftOpen size={18} />
            ) : (
              <PanelLeftClose size={18} />
            )}
          </button>
          <button
            className="mobile-toggle"
            aria-label="Открыть меню"
            onClick={() => setMobile(true)}
          >
            <Menu size={19} />
          </button>
          <span>Лаборатория</span>
          <ChevronRight size={13} />
          <b>{label}</b>
          <CoachDrawer key={route} />
          <span className="local">
            <HardDrive size={14} /> Локально
          </span>
        </div>
        <main key={route}>
          <Suspense fallback={<p>Загрузка…</p>}>{content}</Suspense>
        </main>
      </div>
    </div>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
