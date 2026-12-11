export type Side = 'white' | 'black'
export interface Settings {
  llm_model: string
  llm_api_key: string
  llm_base_url: string
  position_time_limit: number
  position_retry_limit: number
  legacy_cache_enabled: boolean
  threads: number
  hash_mb: number
  multipv: number
  quarantine_days: number
  username: string
  sparring_engine_path: string
  maia_engine_path: string
  maia_weights_path: string
  engine_path: string
  workers: number
  max_total_threads: number
  quick_depth: number
  deep_depth: number
  quick_multipv: number
  deep_multipv: number
  refine_all: boolean
  fast_depth: number
  fast_multipv: number
  research_depth: number
  research_multipv: number
  live_depth: number | null
  adaptive_volatility_cp: number
  adaptive_gap_cp: number
  adaptive_recent_depths: number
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
  transpositions?: number
  bad?: boolean
  uci: string
  san: string
  comment: string
  children: Branch[]
}
export interface SearchIteration {
  depth:number
  score_cp:number
  mate:number|null
  best_move:string
  second_score_cp:number|null
  nodes:number|null
  elapsed_ms:number
  hashfull:number|null
}
export interface Move {
  iterations_json?: SearchIteration[]
  stability_json?: {score_volatility?:number|null;best_move_switches?:number;pv_stability_depth?:number|null;
    critical_gap_stability?:number|null;search_cost_ms?:number}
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
export interface BoardMark {
  orig: string
  dest?: string
  brush: string
}
export interface GameNote {
  history?: string[]
  marks?: BoardMark[]
  ply: number
  comment?: string
  badge?: string
  author: string
  summary_md?: string
  takeaways?: string[]
  arrows?: [string, string, string][]
  highlights?: [string, string][]
  variations?: { label: string; moves: string[]; comment: string }[]
}
export interface FullGame extends Game {
  annotations: GameNote[]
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
  uci: string
  best: string
  best_san: string
  fen: string
  cpl_loss: number
}
type Losses = {
  count: number
  average_loss: number | null
  avg_win_loss: number | null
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
  selected_ids?: number[]
  completed_ids?: number[]
  telemetry?: {
    settings: {
      engine_path: string
      threads: number
      workers: number
      requested_threads: number
      requested_workers: number
      cpu_budget: number
      hash_mb: number
      quick_depth: number
      deep_depth: number
      multipv: number
      quick_multipv: number
      deep_multipv?: number
      position_retry_limit?: number
      position_time_limit: number
    }
    requested_games: number
    skipped_games: number
    elapsed: number
    total_plies?: number
    saved_plies?: number
    truncated_searches?: number
    cache_hits?: number
    cache_sources?: Record<string, number>
    partial_saved?: number
    retries?: number
    singleflight_waits?: number
    pv_hints?: number
    refinements?: number
    refinement_reasons?: Record<string,number>
    workers: {
      id: number
      phase: string
      game_id?: number
      ply?: number
      san?: string
      done_plies?: number
      total_plies?: number
      phase_elapsed?: number
      info_age?: number
      target_depth?: number
      refinement_reason?: string | null
      multipv?: number
      truncated_searches?: number
      error?: string
      engine?: {
        pid: number
        name: string
        path: string
        threads: number | null
        hash_mb: number | null
      }
      search?: {
        source?: string
        cache_source?: string
        completed_depth?: number
        previous_depth?: number
        hashfull?: number
        pv_hint?: { root_depth: number; rank: number; offset: number; pv: string[] }
        depth?: number
        nps?: number
        nodes?: number
        time?: number
      }
    }[]
  } | null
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
  id: number | string
  fen: string
  themes: string | string[]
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

export interface Overview extends Report {
  practical_win_pct: number | null
  critical_accuracy: number | null
  calm_accuracy: number | null
  blunders_per_game: number | null
  radar: { axis: string; user: number | null; opponents: number | null }[]
  growth_levers: (Report['causes'][number] & { impact: number })[]
}
export interface CompareReport {
  metrics: { field: string; label: string; a: number | null; b: number | null; delta: number | null }[]
  radar: { axis: string; a: number | null; b: number | null; delta: number | null }[]
  motifs: { kind: string; theme: string; a: number; b: number; delta: number }[]
  small_sample: boolean
  games_a: number
  games_b: number
}
export interface HeatmapReport {
  cells: {
    square: string
    count: number
    avg_accuracy: number | null
    avg_cpl_loss: number | null
    examples: Evidence[]
  }[]
}
export interface OpeningExplorer {
  fen: string
  moves: {
    uci: string
    san: string
    games: number
    win: number
    draw: number
    loss: number
    avg_eval_move10: number | null
    competitive_acc: number | null
    strict_acc: number | null
  }[]
}
export interface StructureRow {
  name: string
  games: number
  score_pct: number
  strict_acc: number | null
  blunders_per_game: number
}
export interface DeepPatterns {
  missed_motifs: Report['causes']
  allowed_motifs: Report['causes']
  autopsy_examples: Record<string, number[]>
  loss_autopsy: Record<string, number>
  stamina_curve: Metric[]
  time_scatter: { spent_sec: number; cpl_loss: number; is_critical: boolean; game_id: number; ply: number }[]
  rolling_trend: { game_id: number; played: string; value: number | null; n: number }[]
  king_safety: { castling_type: string; opposite_castling: boolean; games: number; score_pct: number; strict_acc: number | null }[]
  opponent_groups: { name: string; games: number; score_pct: number; strict_acc: number | null }[]
}
