import { Chess } from 'chess.js'
import type { Branch } from '../types'
export const emptyTree = (): Branch => ({
  uci: '',
  san: '',
  comment: '',
  children: [],
})
export function push(game: Chess, uci: string) {
  return game.move({
    from: uci.slice(0, 2),
    to: uci.slice(2, 4),
    promotion: uci[4],
  })
}
export function position(fen: string, root: Branch, path: number[]) {
  const game = new Chess(fen)
  let node = root
  for (const index of path) {
    node = node.children[index]
    push(game, node.uci)
  }
  return { game, node }
}
export function change(
  root: Branch,
  path: number[],
  edit: (node: Branch) => Branch,
): Branch {
  if (!path.length) return edit(root)
  return {
    ...root,
    children: root.children.map((n, i) =>
      i === path[0] ? change(n, path.slice(1), edit) : n,
    ),
  }
}
export const examplePgn =
  '[Event "Сицилианская защита"]\n[Opening "Вариант Найдорфа"]\n\n1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 {Ход a6 берёт под контроль b5. Как белым закончить развитие?} *'
export const example = new Chess()
example.loadPgn(examplePgn)
export function fenPgn(fen: string) {
  return new Chess(fen).pgn() || '*'
}
