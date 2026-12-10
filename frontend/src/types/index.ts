export type Side = 'white' | 'black'
export interface Settings {
  username: string
  engine_path: string
  workers: number
  quick_depth: number
  deep_depth: number
}
export interface Game {
  id: number
  white: string
  black: string
  played: string
  opening: string
  eco: string
  result: string
  control: string
  category: string
  reviewed: number
}
export interface Branch {
  uci: string
  san: string
  comment: string
  children: Branch[]
}
export interface Move {
  ply: number
  san: string
  uci: string
  fen: string
  clock: number | null
  spent: number | null
  piece: string
  phase: string
  cp: number | null
  mate: number | null
  accuracy: number | null
  label: string | null
  motifs: string[]
  pv: string[]
  best: string | null
}
export interface FullGame extends Game {
  pgn: string
  start_fen: string
  moves: Move[]
  tree: Branch
}
export interface ChapterItem {
  id: number
  book: string
  title: string
  side: Side
  updated: string
}
export interface Chapter extends ChapterItem {
  kind: 'study' | 'repertoire'
  fen: string
  pgn: string
  tree: Branch
}
export interface Metric {
  name: string
  value: number
  n: number
}
export interface Report {
  personal: boolean
  critical: {
    game_id: number
    ply: number
    san: string
    label: string
    loss: number
    white: string
    black: string
  }[]
  games: number
  reviewed: number
  moves: number
  accuracy: number | null
  results: Record<string, number>
  labels: Record<string, number>
  motifs: Record<string, number>
  phase: Metric[]
  piece: Metric[]
  time: Metric[]
  days: Metric[]
  openings: { name: string; games: number; results: Record<string, number> }[]
  sessions: { start: string; games: number; wins: number }[]
}
export interface Job {
  id: number
  status: 'running' | 'complete' | 'failed' | 'interrupted'
  total: number
  done: number
  errors: string[]
}
export interface Live {
  cp: number
  mate: number | null
  san: string
  depth: number
  pv: string[]
}
export interface Puzzle {
  id: number
  fen: string
  themes: string
  rating: number | null
  source: string
  game_id: number | null
}
export interface Answer {
  correct: boolean
  reply: string | null
  finished: boolean
  solution: string | null
  due: string | null
}
export interface Plan {
  id: number
  created: string
  summary: string
  tasks: { title: string; instruction: string; fen?: string | null }[]
}
