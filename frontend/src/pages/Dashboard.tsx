import { Focus } from '../components/Focus'
import {
  Activity,
  ArrowDownToLine,
  ArrowUpRight,
  BookMarked,
  BookOpen,
  Crosshair,
  Database,
  ScanLine,
  Swords,
  Target,
} from 'lucide-react'
import { useData } from '../api/client'
import { Report, Game } from '../types'
import { ChessBoard } from '../components/ChessBoard'
import { example } from '../components/tree'
import { Header, LinkButton, Loading, RowLink } from '../components/ui'

export function GameRows({
  games,
  selected,
  toggle,
}: {
  games: Game[]
  selected?: number[]
  toggle?: (id: number) => void
}) {
  return (
    <div className="game-rows">
      {games.map((g) => (
        <div className="game-row" key={g.id}>
          {toggle && (
            <input
              type="checkbox"
              aria-label={'Выбрать партию №' + g.id}
              checked={selected?.includes(g.id) ?? false}
              onChange={() => toggle(g.id)}
            />
          )}
          <a href={'#game/' + g.id}>
            <span className="game-icon">
              <Swords size={17} />
            </span>
            <span>
              <strong>
                {g.white} <span className="muted">—</span> {g.black}
              </strong>
              <small>
                {g.opening} · {g.played.slice(0, 10)}
              </small>
            </span>
            <b className="result">{g.result}</b>
            <ArrowUpRight size={15} />
          </a>
        </div>
      ))}
    </div>
  )
}
export default function Dashboard() {
  const stats = useData<Report>('/analytics'),
    games = useData<Game[]>('/games?limit=4')
  const metrics = [
    { name: 'Партий в выборке', value: stats.data?.games, icon: Database },
    { name: 'Разобрано партий', value: stats.data?.reviewed, icon: ScanLine },
    {
      name: 'Средняя точность',
      value: stats.data?.accuracy == null ? '—' : stats.data.accuracy + '%',
      icon: Target,
    },
    { name: 'Ходов оценено', value: stats.data?.moves, icon: Activity },
  ]
  return (
    <>
      <Header
        title="Обзор лаборатории"
        description="Ваши партии, позиции и тренировочный план."
        action={
          <a className="btn" href="#import">
            <ArrowDownToLine size={16} /> Импорт партий
          </a>
        }
      />
      <Focus />
      <div className="metrics">
        {metrics.map(({ name, value, icon: Icon }) => (
          <div className="metric" key={name}>
            <div>
              <small>{name}</small>
              <Icon size={17} />
            </div>
            <strong>{value ?? '—'}</strong>
          </div>
        ))}
      </div>
      {stats.error && <Loading error={stats.error} />}
      <section className="feature">
        <div className="feature-copy">
          <div className="eyebrow">
            <i /> ДЕБЮТНАЯ ПОЗИЦИЯ <span> / B90</span>
          </div>
          <h2>Сицилианская защита</h2>
          <p>
            Вариант Найдорфа после 5…a6. Ход белых. Исследуйте продолжения на
            доске и сохраните свой вариант.
          </p>
          <LinkButton to="example">Разобрать позицию</LinkButton>
        </div>
        <div className="feature-board">
          <ChessBoard fen={example.fen()} last="a7a6" />
        </div>
      </section>
      <div className="dashboard-bottom">
        <section className="panel">
          <div className="spread">
            <h2>Последние партии</h2>
            <a className="sub-link" href="#games">
              Все партии ↗
            </a>
          </div>
          {!games.data ? (
            <Loading error={games.error} />
          ) : games.data.length ? (
            <GameRows games={games.data} />
          ) : (
            <div className="first-import">
              <span className="icon-well">
                <Database />
              </span>
              <strong>Коллекция пока пуста</strong>
              <p>Загрузите файл PGN или синхронизируйте архив Chess.com.</p>
              <a className="sub-link" href="#import">
                Импортировать партии →
              </a>
            </div>
          )}
        </section>
        <section className="panel">
          <h2>Работа на доске</h2>
          {[
            {
              to: 'repertoire',
              title: 'Мой репертуар',
              desc: 'Варианты и отклонения',
              icon: BookMarked,
            },
            {
              to: 'studies',
              title: 'Книги и этюды',
              desc: 'Главы с комментариями',
              icon: BookOpen,
            },
            {
              to: 'training',
              title: 'Тренировка',
              desc: 'Задачи и свои ошибки',
              icon: Crosshair,
            },
          ].map(({ to, title, desc, icon: Icon }) => (
            <RowLink key={to} to={to}>
              <span className="icon-well">
                <Icon size={19} />
              </span>
              <span className="grow">
                <strong>{title}</strong>
                <small>{desc}</small>
              </span>
            </RowLink>
          ))}
        </section>
      </div>
    </>
  )
}
