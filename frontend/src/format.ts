import type { Contest, Family, Rate, TakeRow, TradeClass } from './api'

export const FAMILY: Record<Family, string> = { drake: 'Dragon', elder: 'Elder Dragon', baron: 'Baron', herald: 'Rift Herald', voidgrubs: 'Voidgrubs', atakhan: 'Atakhan' }
export const CONTEST: Record<Contest, string> = { contest: 'Contest', give: 'Give', unclear: 'Unclear' }
export const TRADE: Record<TradeClass, string> = {
  objective_trade: 'Objective trade', tower_trade: 'Tower trade', kill_trade: 'Kill trade', plate_trade: 'Plates only', no_return: 'No return', game_end: 'Game ended',
}

const MINUS = '\u2212'
export const pct = (rate: Rate | undefined, digits = 1) => rate?.pct == null ? '–' : `${rate.pct.toFixed(digits)}%`
export const count = (n: number) => n.toLocaleString('en-US')
export const signed = (value: number | null) => value == null ? '–' : value === 0 ? '0' : `${value > 0 ? '+' : MINUS}${Math.abs(Math.round(value)).toLocaleString('en-US')}`
export const points = (value: number) => `${value >= 0 ? '+' : MINUS}${Math.abs(value).toFixed(1)}`
export const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`
export const offset = (seconds: number) => `${seconds > 0 ? '+' : seconds < 0 ? MINUS : ''}${Math.abs(Math.round(seconds))}s`
export const day = (utc: string) => new Date(utc).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
export const month = (utc: string) => new Date(utc).toLocaleDateString('en-US', { month: 'short', timeZone: 'UTC' })

const title = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

export function objectiveName(take: { family: Family; subtype: string; count: number }) {
  if (take.family === 'drake') return `${title(take.subtype)} Dragon`
  if (take.family === 'voidgrubs') return `Voidgrubs \u00d7${take.count}`
  return FAMILY[take.family]
}

const plural = (n: number, one: string, many = `${one}s`) => n ? `${n} ${n === 1 ? one : many}` : null
/** What the conceding team gained in the window, kills left out because they are shown as a score. */
export const gains = (t: TakeRow) => [plural(t.epics, 'epic'), plural(t.inhibitors, 'inhibitor'), plural(t.towers, 'tower'), plural(t.plates, 'plate')].filter(Boolean).join(', ')
export const isMajor = (t: TakeRow) => t.epics + t.inhibitors + t.towers > 0

/** "red-turret-mid-1" -> "Red mid outer tower". */
export function structureName(target: string) {
  const [side, kind, lane, depth] = target.split('-')
  if (kind === 'nexus') return `${title(side)} Nexus`
  if (kind === 'inhibitor') return `${title(side)} ${lane} inhibitor`
  if (lane === 'base') return `${title(side)} Nexus tower`
  return `${title(side)} ${lane} ${({ 1: 'outer', 2: 'inner', 3: 'inhibitor' } as Record<string, string>)[depth] ?? ''} tower`.replace('  ', ' ')
}
