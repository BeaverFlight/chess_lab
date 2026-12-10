import { Branch } from '../types'
export function MoveTree({
  root,
  path,
  choose,
  start,
}: {
  root: Branch
  path: number[]
  choose: (v: number[]) => void
  start: number
}) {
  const chips = []
  let node = root,
    depth = 0
  const trail: number[] = []
  while (node.children.length) {
    const chosen = path[depth] ?? 0
    for (let i = 0; i < node.children.length; i++) {
      const next = node.children[i],
        nextPath = [...trail, i],
        ply = start + depth
      chips.push(
        <button
          key={nextPath.join('-')}
          className={
            'move ' +
            (i ? 'variation ' : '') +
            (nextPath.join('.') === path.join('.') ? 'active' : '')
          }
          onClick={() => choose(nextPath)}
          title={next.comment || undefined}
        >
          {i ? '↳ ' : ''}
          {Math.floor(ply / 2) + 1}
          {ply % 2 ? '…' : '.'} {next.san}
          {next.comment ? ' •' : ''}
        </button>,
      )
    }
    trail.push(chosen)
    node = node.children[chosen]
    depth++
  }
  return (
    <div className="move-tree">
      {chips.length ? chips : <small>Сделайте первый ход на доске.</small>}
    </div>
  )
}
