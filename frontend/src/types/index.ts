export type Side = 'white' | 'black'
export interface Settings {
  threads: number
  hash_mb: number
  multipv: number
  quarantine_days: number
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
  cp_before: number | null
  strict_accuracy: number | null
  cpl_loss: number | null
  is_top1: number
  is_competitive: number
  allowed_motifs: string[]
  missed_motifs: string[]
  user_comment: string
  psych_tags: string[]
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
  scores: Record<Side, Scores>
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
type Evidence = {
  game_id: number
  ply: number
  san: string
  best: string
  fen: string
  cpl_loss: number
}
type Losses = {
  count: number
  average_loss: number | null
  examples: Evidence[]
}
export interface Report extends Scores {
  opp_accuracy: number | null
  accuracy_edge: number | null
  bad_exchanges: Losses
  causes: (Losses & { theme: string; kind: string })[]
  spent: (Metric & { blunder_rate: number })[]
  session_position: (Metric & { blunder_rate: number })[]
  streaks: { name: string; n: number; win_rate: number | null }[]
  blown_wins: {
    game_id: number
    players: string
    ply: number
    peak_win_pct: number
    ended_with_advantage: boolean
  }[]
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
export interface Scores {
  combat_accuracy: number | null
  strict_accuracy: number | null
  finishing_accuracy: number | null
  practical_accuracy: number | null
  acpl: number | null
  top1_rate: number | null
}
export interface Live {
  threat_move?: string
  top_lines?: { san: string; cp: number; mate: number | null }[]
  cp: number
  mate: number | null
  san: string
  depth: number
  pv: string[]
}
export interface Puzzle {
  round?: number
  cursor?: number
  size?: number
  prompt?: string
  id: number
  fen: string
  themes: string
  rating: number | null
  source: string
  game_id: number | null
}
export interface Answer {
  played_uci?: string
  refutation_pv: string[]
  explanation?: string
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
