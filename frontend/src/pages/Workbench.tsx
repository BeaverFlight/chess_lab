import { PositionIntelligence } from '../components/PositionIntelligence'
import { CalculationJournal } from '../components/CalculationJournal'
import { askCoach, useCoachSources } from '../components/CoachDrawer'
import { withNotes } from '../components/gameNotes'
import { BookStats } from '../components/BookStats'
import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Chess, DEFAULT_POSITION } from 'chess.js'
import {
  ArrowLeftRight,
  ChevronFirst,
  ChevronLast,
  ChevronLeft,
  ChevronRight,
  Crosshair,
  Download,
  Save,
} from 'lucide-react'
import { api, download, message, useData } from '../api/client'
import {
  BoardMark,
  GameNote,
  Branch,
  Chapter,
  FullGame,
  Live,
  Settings,
  Side,
} from '../types'
import { BlindNote } from '../components/BlindNote'
import { ScoreGrid } from '../components/ScoreGrid'
import { ChessBoard } from '../components/ChessBoard'
import { EnginePanel, EvalBar, score } from '../components/EnginePanel'
import { Batch } from '../components/Batch'
import { ConvergencePanel } from '../components/ConvergencePanel'
import { MoveTree } from '../components/MoveTree'
import {
  change,
  emptyTree,
  example,
  examplePgn,
  fenPgn,
  position,
  push,
} from '../components/tree'
import { Header, Loading, Notice, go } from '../components/ui'

import { OpeningNodePanel } from '../components/OpeningNodePanel'
import { RepertoireDrill } from '../components/RepertoireDrill'
const EvaluationChart = lazy(() => import('../components/EvaluationChart'))
interface Book {
  book?: string
  fen: string
  pgn: string
  tree: Branch
  title: string
  side: Side
  kind: Chapter['kind']
  id?: number
}
const sample: Book = {
  fen: DEFAULT_POSITION,
  pgn: examplePgn,
  tree: emptyTree(),
  title: 'Сицилианская защита · Найдорф',
  side: 'white',
  kind: 'study',
}
let leaf = sample.tree
for (const m of example.history({ verbose: true })) {
  const next = {
    ...emptyTree(),
    uci: m.from + m.to + (m.promotion || ''),
    san: m.san,
  }
  leaf.children.push(next)
  leaf = next
}
leaf.comment = 'Ход a6 берёт под контроль b5. Как белым закончить развитие?'
export function Example() {
  return <Workbench book={sample} initial={10} />
}
export function Sandbox({ fen }: { fen?: string }) {
  try {
    const pos = new Chess(fen || DEFAULT_POSITION)
    return (
      <Workbench
        book={{
          fen: pos.fen(),
          pgn: fenPgn(pos.fen()),
          tree: emptyTree(),
          title: 'Свободная доска',
          kind: 'study',
          side: pos.turn() === 'w' ? 'white' : 'black',
        }}
      />
    )
  } catch {
    return <Notice text="Некорректная позиция FEN" />
  }
}
export function StudyBoard({ id, ply }: { id: string; ply?: string }) {
  const { data, error } = useData<Chapter>('/studies/' + id)
  return data ? <Workbench book={data} initial={Math.max(0,Number(ply)||0)} /> : <Loading error={error} />
}
export function GameBoard({ id, ply }: { id: string; ply?: string }) {
  const { data: g, error, refresh } = useData<FullGame>('/games/' + id),
    s = useData<Settings>('/settings')
  return g ? (
    <Workbench
      game={g}
      onReview={refresh}
      initial={Math.min(g.moves.length, Math.max(0, Number(ply) || 0))}
      book={{
        fen: g.start_fen,
        pgn: g.pgn,
        tree: g.tree,
        kind: 'study',
        side:
          s.data?.username &&
          s.data.username.toLowerCase() === g.black.toLowerCase()
            ? 'black'
            : 'white',
        title: g.white + ' — ' + g.black,
      }}
    />
  ) : (
    <Loading error={error} />
  )
}
function treePayload(node: Branch): unknown {
  return {
    uci: node.uci,
    comment: node.comment,
    children: node.children.map(treePayload),
  }
}
function Workbench({
  book,
  game,
  onReview,
  initial = 0,
}: {
  book: Book
  game?: FullGame
  onReview?: () => void
  initial?: number
}) {
  const [draft, setDraft] = useState<Branch>(),
    [requestedPath, setPath] = useState<number[]>(() => Array(initial).fill(0))
  const [side, setSide] = useState<Side>(book.side),
    [tension, setTension] = useState(false),
    [live, setLive] = useState<Live | null>(null)
  const [name, setName] = useState(book.title),
    [notice, setNotice] = useState(''),
    [saving, setSaving] = useState(false),
    [dirty, setDirty] = useState(false)
  const [journal, openJournal] = useState(false)
  const [blind, setBlind] = useState(false)
  const [drill, setDrill] = useState(false)
  const config = useData<Settings>('/settings')
  const [pending, setPending] = useState<GameNote[]>([])
  const root = useMemo(
    () =>
      withNotes(
        draft || book.tree,
        [...(game?.annotations || []), ...pending],
        book.fen,
      ),
    [draft, book.tree, game?.annotations, pending, book.fen],
  )
  const path = useMemo(() => {
    let n = root
    const valid: number[] = []
    for (const i of requestedPath) {
      if (!n.children[i]) break
      valid.push(i)
      n = n.children[i]
    }
    return valid
  }, [requestedPath, root])
  const { game: pos, node } = useMemo(
    () => position(book.fen, root, path),
    [book.fen, root, path],
  )
  const fen = pos.fen(),
    main =
      path.every((i) => i === 0) && (!game || path.length <= game.moves.length),
    annotation = main && path.length ? game?.moves[path.length - 1] : undefined
  const history = pos.history({ verbose: true }).map((m) => m.lan)
  const positionKey = history.join(' ')
  const personal = game?.annotations.find(
    (n) => n.author === 'user' && n.history?.join(' ') === positionKey,
  )
  const [drawings, setDrawings] = useState<{
    key: string
    marks: BoardMark[]
  }>()
  const personalMarks =
    drawings?.key === positionKey ? drawings.marks : personal?.marks || []
  const notes = (game?.annotations || []).filter(
    (n) => n.author === 'coach' && n.ply === path.length && main,
  )
  const nextNotes = (game?.annotations || []).filter(
    (n) => n.author === 'coach' && n.ply === path.length + 1 && main,
  )
  const shownNotes = notes.filter((n) => n.ply > 0)
  const marksForMove = shownNotes.length ? shownNotes : nextNotes
  function editGameNode(line: string[], comment: string) {
    const key = line.join(' ')
    setPending((previous) => [
      ...previous.filter((n) => n.history?.join(' ') !== key),
      { author: 'user', ply: line.length, history: line, comment },
    ])
    setDirty(true)
  }
  const fullSource = {
    label: 'Досье всей партии для ИИ',
    url: '/coach/context/game/' + game?.id,
    preset: 'game',
  }
  const positionSource = {
    label: 'Разобрать текущий ход с ИИ',
    url:
      '/coach/context/position?fen=' +
      encodeURIComponent(fen) +
      (game && main ? '&game_id=' + game.id + '&ply=' + path.length : ''),
    preset: 'game',
  }
  const chapterSource = {
    label: 'Обсудить главу и текущую ветку',
    url: '/coach/context/study/' + book.id + '?fen=' + encodeURIComponent(fen),
    preset: book.kind === 'repertoire' ? 'repertoire' : 'lesson',
  }
  const sources = game
    ? [
        fullSource,
        positionSource,
        {
          ...fullSource,
          label: 'Только ключевые моменты',
          url: fullSource.url + '?mode=blunders',
        },
      ]
    : book.id
      ? [chapterSource, positionSource]
      : [positionSource]
  useCoachSources(sources)
  useEffect(() => {
    setSide(book.side)
  }, [book.side])
  useEffect(() => {
    function guard(e: BeforeUnloadEvent) {
      if (dirty) {
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', guard)
    return () => window.removeEventListener('beforeunload', guard)
  }, [dirty])
  function move(uci: string) {
    try {
      const m = push(new Chess(fen), uci)
      let index = node.children.findIndex((n) => n.uci === uci)
      if (index < 0) {
        index = node.children.length
        if (game) editGameNode([...history, uci], '')
        else
          setDraft(
            change(root, path, (n) => ({
              ...n,
              children: [...n.children, { ...emptyTree(), uci, san: m.san }],
            })),
          )
        setDirty(true)
      }
      setPath([...path, index])
    } catch (e) {
      setNotice(message(e))
    }
  }
  async function save() {
    setSaving(true)
    try {
      const saved = await api<Chapter>(
        '/studies' + (book.id ? '/' + book.id : ''),
        book.id ? 'PUT' : 'POST',
        {
          title: name,
          book: book.book ?? '',
          kind: book.kind,
          side: book.side,
          pgn: book.pgn,
          tree: treePayload(root),
        },
      )
      setDraft(undefined)
      setDirty(false)
      if (book.id) window.dispatchEvent(new Event('coach-applied'))
      setNotice('Глава сохранена')
      if (!book.id) go('chapter/' + saved.id)
    } catch (e) {
      setNotice(message(e))
    } finally {
      setSaving(false)
    }
  }
  async function exportPgn() {
    try {
      const pgn = await api<string>('/studies/export', 'POST', {
        title: name,
        book: book.book ?? '',
        kind: book.kind,
        side: book.side,
        pgn: book.pgn,
        tree: treePayload(root),
      })
      download('chesslab.pgn', pgn, 'application/x-chess-pgn')
    } catch (e) {
      setNotice(message(e))
    }
  }
  const origin = new Chess(book.fen)
  const offset =
    (Number(book.fen.split(' ')[5]) - 1) * 2 + (origin.turn() === 'b' ? 1 : 0)
  const bestLine = annotation?.pv.length
    ? (() => {
        const b = new Chess(annotation.fen)
        return annotation.pv
          .slice(0, 8)
          .map((m) => push(b, m).san)
          .join(' ')
      })()
    : ''
  if (journal && game) return <CalculationJournal gameId={game.id} ply={path.length+1} close={()=>openJournal(false)} backLabel="К партии" />
  return (
    <>
      <Header
        title={book.title}
        description={
          game
            ? [game.opening, game.category, game.control, game.result].join(
                ' · ',
              )
            : book.kind === 'repertoire'
              ? 'Дебютный репертуар'
              : book.book || 'Исследование позиции'
        }
        action={
          <button onClick={exportPgn}>
            <Download size={16} /> Экспорт PGN
          </button>
        }
      />
      {game && (
        <div className="toolbar drill-toggle">
          {main && game.moves[path.length]?.best && <button onClick={()=>openJournal(true)}>Записать свой расчёт</button>}
          <label>
            <input
              type="checkbox"
              checked={blind}
              onChange={(e) => {
                if (
                  !e.target.checked &&
                  !game.moves.some((m) => m.user_comment || m.psych_tags.length)
                ) {
                  setNotice('Сохраните заметку или тег хотя бы к одному ходу')
                  return
                }
                setBlind(e.target.checked)
                setLive(null)
              }}
            />{' '}
            Слепой разбор
          </label>
          <button
            onClick={async () => {
              try {
                const r = await api<{ id: number }>(
                  '/sparring/replay?' +
                    new URLSearchParams({
                      game_id: String(game.id),
                      ply: String(path.length),
                      side: book.side,
                    }),
                  'POST',
                )
                go('sparring/' + r.id)
              } catch (e) {
                setNotice(message(e))
              }
            }}
            disabled={!main || pos.isGameOver()}
          >
            Переиграть с ботом отсюда
          </button>
        </div>
      )}
      {book.kind === 'repertoire' && (
        <div className="toolbar drill-toggle">
          <button aria-pressed={drill} onClick={() => setDrill(!drill)}>
            {drill ? 'Закрыть тренировку' : 'Тренировать линию'}
          </button>
        </div>
      )}
      {drill && (
        <div className="measure">
          <RepertoireDrill root={root} fen={book.fen} side={book.side} />
        </div>
      )}
      {!blind && (
        <div className="toolbar">
          {sources.slice(0, game ? 2 : 1).map((s) => (
            <button key={s.url} onClick={() => askCoach(s, true)}>
              {s.label}
            </button>
          ))}
          {game && (
            <button onClick={() => askCoach(fullSource)}>
              Применить ответ ИИ
            </button>
          )}
        </div>
      )}
      <div className="workbench" hidden={drill}>
        <div>
          <div className="board-caption">
            <span className={'disc ' + (side === 'white' ? 'black' : '')} />
            {side === 'white'
              ? game?.black || 'Чёрные'
              : game?.white || 'Белые'}
          </div>
          <div className="board-with-eval">
            {!blind && <EvalBar cp={live?.cp ?? annotation?.cp ?? null} />}
            <ChessBoard
              fen={fen}
              side={side}
              onMove={move}
              last={node.uci}
              onDraw={(marks) => {
                setDrawings({ key: positionKey, marks })
                setDirty(true)
              }}
              marks={
                !blind
                  ? [
                      ...personalMarks,
                      ...marksForMove.flatMap((n) =>
                        (n.arrows || []).map(([orig, dest, brush]) => ({
                          orig,
                          dest,
                          brush,
                        })),
                      ),
                      ...marksForMove.flatMap((n) =>
                        (n.highlights || []).map(([orig, brush]) => ({
                          orig,
                          brush,
                        })),
                      ),
                    ]
                  : undefined
              }
              tension={!blind && tension}
              hint={blind ? undefined : live?.pv[0]}
              threat={blind ? undefined : live?.threat_move}
            />
          </div>
          <div className="board-caption">
            <span className={'disc ' + (side === 'black' ? 'black' : '')} />
            {side === 'white'
              ? game?.white || 'Белые'
              : game?.black || 'Чёрные'}
            <small>
              {pos.isCheckmate()
                ? 'Мат'
                : pos.isGameOver()
                  ? 'Партия завершена'
                  : pos.turn() === 'w'
                    ? 'Ход белых'
                    : 'Ход чёрных'}
            </small>
          </div>
          <div className="board-controls">
            <button
              title="Перевернуть доску"
              aria-label="Перевернуть доску"
              onClick={() => setSide(side === 'white' ? 'black' : 'white')}
            >
              <ArrowLeftRight size={17} />
            </button>
            <button
              aria-label="Атакованные фигуры"
              title="Атакованные фигуры"
              aria-pressed={tension}
              onClick={() => setTension(!tension)}
            >
              <Crosshair size={17} />
            </button>
            <span className="grow" />
            <button
              aria-label="В начало"
              disabled={!path.length}
              onClick={() => setPath([])}
            >
              <ChevronFirst />
            </button>
            <button
              aria-label="Предыдущий ход"
              disabled={!path.length}
              onClick={() => setPath(path.slice(0, -1))}
            >
              <ChevronLeft />
            </button>
            <button
              aria-label="Следующий ход"
              disabled={!node.children.length}
              onClick={() => setPath([...path, 0])}
            >
              <ChevronRight />
            </button>
            <button
              aria-label="В конец"
              disabled={!node.children.length}
              onClick={() => {
                let n = node
                const p = [...path]
                while (n.children.length) {
                  p.push(0)
                  n = n.children[0]
                }
                setPath(p)
              }}
            >
              <ChevronLast />
            </button>
          </div>
          {!blind && game?.reviewed === 1 && (
            <Suspense fallback={null}>
              <EvaluationChart
                moves={game.moves}
                current={main ? path.length : -1}
                choose={(ply) => setPath(Array(ply).fill(0))}
              />
            </Suspense>
          )}
          {!blind && annotation && (
            <section className="panel">
              <div className="spread">
                <h3>
                  {annotation.san} · {annotation.phase}
                </h3>
                <b className="mint">{annotation.label || 'Без оценки'}</b>
              </div>
              <p>
                {annotation.accuracy !== null
                  ? 'Практическая точность ' +
                    annotation.accuracy.toFixed(1) +
                    '% · Оценка ' +
                    score(annotation.cp, annotation.mate)
                  : ''}
                {annotation.clock !== null
                  ? ' · На часах ' + annotation.clock + ' сек'
                  : ''}
                {annotation.spent !== null
                  ? ' · Потрачено ' + annotation.spent + ' сек'
                  : ''}
              </p>
              {annotation.cp_before != null && (
                <p>
                  {annotation.is_competitive
                    ? 'Боевая позиция'
                    : 'Вне боевого диапазона'}{' '}
                  · {annotation.is_top1 ? 'Top-1 с допуском' : 'Вне Top-1'} ·{' '}
                  {annotation.cp_before *
                    (annotation.fen.split(' ')[1] === 'w' ? 1 : -1) >
                  300
                    ? 'Реализация перевеса'
                    : 'Без решающего перевеса'}
                </p>
              )}
              {bestLine && (
                <p>
                  Вариант движка до хода:{' '}
                  <span className="notation">{bestLine}</span>
                </p>
              )}
              <small>
                {annotation.strict_accuracy != null &&
                  'Объективная ' +
                    annotation.strict_accuracy.toFixed(1) +
                    '% · Потеря ' +
                    annotation.cpl_loss +
                    ' сп · '}
                {[
                  ...annotation.motifs,
                  ...annotation.allowed_motifs,
                  ...annotation.missed_motifs,
                ].join(' · ')}
              </small>
            </section>
          )}
        </div>
        <aside className="stack">
          {!blind &&
            game?.annotations
              .filter((n) => n.ply === 0 && n.summary_md)
              .map((n, i) => (
                <section key={i} className="panel">
                  <h3>Итог тренера</h3>
                  <p>{n.summary_md}</p>
                  {n.takeaways?.map((t, k) => <p key={k}>{t}</p>)}
                </section>
              ))}
          {!blind &&
            shownNotes.map((n, i) => (
              <section className="panel" key={i}>
                <h3>{n.badge || 'Комментарий к ходу'}</h3>
                <p>{n.comment}</p>
                <button onClick={() => setPath(Array(n.ply - 1).fill(0))}>
                  Позиция до хода со стрелками
                </button>
                {n.variations?.map((v, j) => (
                  <button
                    key={j}
                    onClick={() => {
                      const anchor = Array(n.ply - 1).fill(0)
                      const parent = position(book.fen, root, anchor).node
                      const child = parent.children.findIndex(
                        (c) => c.uci === v.moves[0],
                      )
                      if (child >= 0) setPath([...anchor, child])
                    }}
                  >
                    {v.label}
                  </button>
                ))}
              </section>
            ))}
          {!main && game && (
            <button
              onClick={() =>
                setPath(
                  Array(
                    Math.min(
                      path.findIndex((i) => i !== 0) < 0
                        ? path.length
                        : path.findIndex((i) => i !== 0),
                      game.moves.length,
                    ),
                  ).fill(0),
                )
              }
            >
              Вернуться в главную линию
            </button>
          )}
          {book.kind === 'repertoire' && (
            <><BookStats fen={fen} side={book.side} comment={node.comment} />{dirty?<p className="muted">Сохраните изменения главы, чтобы редактировать общие узлы графа.</p>:<OpeningNodePanel fen={fen} side={book.side} />}</>
          )}
          {game && !blind && (
            <a className="btn" href={'#coach/' + game.id}>
              Досье этой партии
            </a>
          )}
          {game && annotation && onReview && (
            <BlindNote
              key={annotation.ply}
              id={game.id}
              move={annotation}
              saved={onReview}
            />
          )}
          {!blind && game?.reviewed === 1 && (
            <ScoreGrid
              scores={game.scores[book.side]}
              title={
                book.side === 'white' ? 'Точность белых' : 'Точность чёрных'
              }
            />
          )}
          {!blind && (
            <EnginePanel
              startFen={book.fen}
              history={pos
                .history({ verbose: true })
                .map((m) => m.lan)
                .join(' ')}
              fen={fen}
              depth={config.data?.live_depth ?? config.data?.deep_depth ?? 16}
              onEval={setLive}
            />
          )}
          {!blind && game && main && <PositionIntelligence key={path.length} gameId={game.id} ply={game.moves[path.length]?.ply} fen={fen}/>}
          {!blind && game && main && game.moves[path.length] && <ConvergencePanel key={path.length} gameId={game.id} move={game.moves[path.length]}/>}
          <section className="panel">
            <h2>Дерево вариантов</h2>
            <MoveTree
              badges={
                blind
                  ? []
                  : game?.annotations
                      .filter((n) => n.author === 'coach')
                      .map((n) => n.ply)
              }
              root={root}
              path={path}
              choose={setPath}
              start={offset}
            />
            {!blind && game && onReview && (
              <>
                <Batch ids={[game.id]} onDone={onReview} />
                {game.reviewed > 0 && (
                  <button
                    onClick={() => {
                      const m = game.moves.find(
                        (m) =>
                          m.ply > path.length &&
                          [
                            'Ошибка',
                            'Зевок',
                            'Упущенный мат',
                            'Нечёткое добивание',
                          ].includes(m.label || ''),
                      )
                      if (m) setPath(Array(m.ply).fill(0))
                      else setNotice('Дальше ошибок и зевков нет')
                    }}
                  >
                    К следующей ошибке
                  </button>
                )}
              </>
            )}
          </section>
          <section className="panel form">
            <h2>Заметки к позиции</h2>
            <textarea
              aria-label="Комментарий к позиции"
              rows={3}
              value={node.comment}
              placeholder="Идея хода или вопрос к тренеру…"
              onChange={(e) => {
                if (game) editGameNode(history, e.target.value)
                else
                  setDraft(
                    change(root, path, (n) => ({
                      ...n,
                      comment: e.target.value,
                    })),
                  )
                setDirty(true)
              }}
            />
            {game && (
              <button
                onClick={async () => {
                  try {
                    await api('/games/' + game.id + '/annotation', 'PUT', {
                      history,
                      comment: node.comment,
                      marks: personalMarks,
                    })
                    onReview?.()
                    setDirty(
                      pending.some((n) => n.history?.join(' ') !== positionKey),
                    )
                    setNotice('Позиция и вариант сохранены в партии')
                  } catch (e) {
                    setNotice(message(e))
                  }
                }}
              >
                Сохранить заметку и вариант в партии
              </button>
            )}
            <label>
              Название главы
              <input
                value={name}
                onChange={(e) => {
                  setName(e.target.value)
                  setDirty(true)
                }}
              />
            </label>
            <button
              className="primary"
              disabled={saving || !name.trim()}
              onClick={save}
            >
              <Save size={16} />
              {book.id ? 'Сохранить главу' : 'Сохранить как главу'}
            </button>
            {dirty && <small>Есть несохранённые изменения</small>}
          </section>
          <Notice text={notice} />
        </aside>
      </div>
    </>
  )
}
