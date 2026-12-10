import { Chess } from 'chess.js'
import type { Branch, GameNote } from '../types'
import { push } from './tree'

// Merge into a fresh tree so a patch refresh never mutates a user's draft.
export function withNotes(base: Branch, notes: GameNote[], fen: string) {
  const root = structuredClone(base)
  for (const n of notes) {
    if (n.history) {
      let child = root
      const position = new Chess(fen)
      for (const uci of n.history) {
        const san = push(position, uci).san
        let next = child.children.find((c) => c.uci === uci)
        if (!next) {
          next = { uci, san, comment: '', children: [] }
          child.children.push(next)
        }
        child = next
      }
      child.comment = n.comment || ''
      continue
    }
    if (!n.ply || n.author !== 'coach') continue
    let node = root
    const board = new Chess(fen)
    for (let i = 1; i < n.ply && node.children[0]; i++) {
      node = node.children[0]
      push(board, node.uci)
    }
    for (const v of n.variations || []) {
      let branch = node
      const pos = new Chess(board.fen())
      for (const uci of v.moves) {
        const san = push(pos, uci).san
        let next = branch.children.find((c) => c.uci === uci)
        if (!next) {
          next = { san, uci, comment: '', children: [] }
          branch.children.push(next)
        }
        branch = next
      }
      if (v.comment)
        branch.comment = [branch.comment, v.comment].filter(Boolean).join('\n')
    }
  }
  return root
}
