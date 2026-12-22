import { useCallback, useEffect, useState } from 'react'

export type Era = '2025' | '2026'
export type SubEra = '2025_pre_15_9' | '2025_post_15_9'
export type Phase = 'mid_late' | 'early' | 'all'
export type Family = 'drake' | 'elder' | 'baron' | 'herald' | 'voidgrubs' | 'atakhan'
export type Contest = 'give' | 'unclear' | 'contest'
export type TradeClass = 'game_end' | 'objective_trade' | 'tower_trade' | 'kill_trade' | 'plate_trade' | 'no_return'
export type Role = 'conceding' | 'taking'
export type Side = 'blue' | 'red'
export type Format = 'best-of-1' | 'best-of-3' | 'best-of-5'
export type SortKey = 'date' | 'clock' | 'objective' | 'contest' | 'return' | 'gold'

export interface Rate { count: number; n: number; pct: number | null }
export interface Caveat { code: string; text: string }
export interface TeamRef { team_id: string; name: string }
export interface Team extends TeamRef { leagues: string[]; games: Record<Era, number>; availability: '2025_only' | '2026_only' | 'both' }

export interface Meta {
  teams: Team[]
  eras: { era: Era; n: number }[]
  build_info: Record<string, unknown>
  champions: { version: string; icon_url: string; keys: Record<string, string> }
}

export interface TakeBlock {
  n: number; n_total: number; n_truncated: number; n_forced_gives: number; low_sample: boolean
  contest_class: Record<Contest, Rate>
  trade_class: Partial<Record<TradeClass, Rate>>
  major_return: Rate; any_return: Rate
  avg_gold_diff_delta_60s: number | null
}
export interface RoleCard extends TakeBlock { avg_gold_swing_for_team: number | null; by_family: Partial<Record<Family, TakeBlock>> }
export interface Profile { team: TeamRef; n: number; conceding: RoleCard; taking: RoleCard }
export interface Summary { n: number; scout: Profile; self_scout: Profile; baseline: TakeBlock; caveats: Caveat[] }

export interface TakeRow {
  take_id: number; game_no: number; patch: string; event: string; start_utc: string; clock_s: number
  family: Family; subtype: string; count: number; team_id: string; team_name: string; other_team_name: string
  contest_class: Contest; enemies_2000: number; enemies_dead: number; forced_give: number
  trade_class: TradeClass; towers: number; plates: number; inhibitors: number; epics: number; conceding_kills: number; taking_kills: number
  gold_diff_delta_60s: number; truncated: number; role: Role
}
export interface TakeList { n: number; limit: number; offset: number; takes: TakeRow[]; caveats: Caveat[] }

export interface Spot { slot: number; x: number | null; y: number | null; alive: boolean; jump: boolean }
export interface Frame { offset_s: number; players: Spot[] }
export interface Player { slot: number; team_id: string; player_name: string; champion: string; side: Side; icon_key: string | null }
export type EventKind = 'epic' | 'tower' | 'inhibitor' | 'nexus' | 'plate' | 'kill'
export interface WindowEvent { seq: number; offset_s: number; kind: EventKind; team_id: string; target: string; x: number; y: number; target_slot: number | null }
export interface GoldPoint { offset_s: number; gold_diff_blue: number; gold_diff_taking: number }
export interface TakeDetail {
  objective_take: { take_id: number; clock_s: number; family: Family; subtype: string; count: number; team_id: string; x: number; y: number; allies_near: number; enemies_2000: number; enemies_dead: number; contest_class: Contest }
  trade_window: { other_team_id: string; trade_class: TradeClass; gold_diff_delta_60s: number; truncated: number }
  game: { game_no: number; patch: string; duration_s: number; blue_team_id: string; red_team_id: string; blue_team_name: string; red_team_name: string; winner_team_id: string; event: string; start_utc: string }
  players: Player[]; window_events: WindowEvent[]; window_positions: Frame[]; gold_timeline: GoldPoint[]
  trail_rules: { step_s: number }
}

export interface CellStats { n: number; wins: number; losses: number; win_rate: Rate; avg_duration_s: number | null; low_sample: boolean }
export interface ObjectiveStats { takes_by_team: Rate; opponent_takes: number; team_response: Record<Contest, Rate> }
export interface MatrixCell extends CellStats { side: Side; pick: 'first' | 'second'; possible: boolean; objectives: ObjectiveStats; all_teams_win_rate: Rate }
export interface GameSlice {
  n: number; overall: CellStats; matrix: MatrixCell[]; by_side: Record<Side, CellStats>; by_pick: Record<'first' | 'second', CellStats> | null
  objectives_by_family: Record<Side, Partial<Record<Family, ObjectiveStats>>>
}
export interface AfterResult extends CellStats { cells: ({ side: Side; pick: 'first' | 'second' } & Rate)[] }
export interface EraBlock extends GameSlice {
  era: Era; confounded: boolean; previous_game: { note: string; after_loss: AfterResult; after_win: AfterResult }
  game_1: GameSlice; later_games: GameSlice
}
export interface Matrix { eras: Partial<Record<Era, EraBlock>>; caveats: Caveat[] }

export type Tag = 'signature' | 'ban_target' | 'flex'
export interface Champion {
  champion: string; icon_key: string | null; tags: Tag[]
  picks: { n: number; wins: number; win_rate: Rate; low_sample: boolean }
  picked_by: { player_name: string; n: number; team_games: number; first_game_utc: string; last_game_utc: string }[]
  split_stint: boolean; signature_of: string[]
  bans_against: { n: number; game_rate: Rate; series_rate: Rate; in_game_1: number }
}
export interface Watchlist {
  n: { games: number; series: number }; record: { n: number; wins: number; win_rate: Rate }
  tag_rules: Record<string, string>; champions_total: number; champions: Champion[]; caveats: Caveat[]
}

export interface AuthStatus { authenticated: boolean; auth_required: boolean }

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

let onSignedOut = () => {}
/** Called when a data request is refused, for example because the session expired. */
export function setSignedOutHandler(handler: () => void) { onSignedOut = handler }

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, { credentials: 'include', ...init })
  } catch (error) {
    if (init?.signal?.aborted) throw error
    throw new ApiError(0, 'The server is not reachable.')
  }
  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/api/auth/')) onSignedOut()
    const detail = (body as { detail?: unknown } | null)?.detail
    const fallback = response.status >= 500 ? 'The server is not reachable or failed to answer.' : `Request failed (${response.status}).`
    throw new ApiError(response.status, typeof detail === 'string' ? detail : fallback)
  }
  return body as T
}

export const auth = {
  status: () => request<AuthStatus>('/api/auth/status'),
  login: (password: string) => request<AuthStatus>('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) }),
  logout: () => request<AuthStatus>('/api/auth/logout', { method: 'POST' }),
}

type Param = string | number | boolean | null | undefined
export function url(path: string, params: Record<string, Param>) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) if (value !== null && value !== undefined && value !== '') query.set(key, String(value))
  return `${path}?${query}`
}

/** Fetches path. While the next response loads, data keeps the previous one and loading is true. Pass null to skip. */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ path: string | null; data: T | null; error: string | null }>({ path: null, data: null, error: null })
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (!path) return
    const abort = new AbortController()
    request<T>(path, { signal: abort.signal }).then(
      data => { if (!abort.signal.aborted) setState({ path, data, error: null }) },
      (error: Error) => { if (!abort.signal.aborted) setState({ path, data: null, error: error.message }) },
    )
    return () => abort.abort()
  }, [path, attempt])
  const retry = useCallback(() => { setState({ path: null, data: null, error: null }); setAttempt(n => n + 1) }, [])
  return { data: path ? state.data : null, error: path ? state.error : null, loading: path !== null && state.path !== path, retry }
}
