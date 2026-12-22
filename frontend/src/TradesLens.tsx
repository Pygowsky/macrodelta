import type { ReactNode } from 'react'
import { useEffect, useState } from 'react'
import type { Contest, Era, Family, Meta, Phase, Profile, Role, RoleCard, SortKey, SubEra, Summary, TakeList, TakeRow, Team, TradeClass } from './api'
import { url, useApi } from './api'
import { CONTEST, clock, count, day, FAMILY, gains, isMajor, objectiveName, pct, points, signed, TRADE } from './format'
import { Replay } from './Replay'
import { N, Problem, ResponseSplit, Segmented, Select, TeamPicker, Toggle } from './ui'

export interface TradeFilters { role: Role; phase: Phase; family: Family | 'all'; contest: Contest | 'all'; noForced: boolean; noTruncated: boolean; subEra: SubEra | 'all' }
export const DEFAULT_FILTERS: TradeFilters = { role: 'conceding', phase: 'mid_late', family: 'all', contest: 'all', noForced: false, noTruncated: true, subEra: 'all' }
const PAGE = 25

interface Props {
  meta: Meta; team: Team; self: string; era: Era; filters: TradeFilters; onFilters: (f: TradeFilters) => void
  take: number | null; onTake: (id: number | null) => void; onSelf: (id: string) => void
}

export function TradesLens({ meta, team, self, era, filters, onFilters, take, onTake, onSelf }: Props) {
  const f = filters
  const set = (change: Partial<TradeFilters>) => { onFilters({ ...f, ...change }); onTake(null) }
  const scope = {
    team_id: team.team_id, era, sub_era: f.subEra === 'all' ? null : f.subEra, phase: f.phase, family: f.family === 'all' ? null : f.family,
    contest_class: f.contest === 'all' ? null : f.contest, exclude_forced_gives: f.noForced, exclude_truncated: f.noTruncated,
  }
  const summary = useApi<Summary>(url('/api/macro/summary', { ...scope, self_team_id: self }))
  const families = (Object.keys(FAMILY) as Family[]).filter(x => era === '2025' || x !== 'atakhan')

  return (
    <main>
      <div className="filters">
        <Segmented<Phase> label="Game phase" value={f.phase} onChange={phase => set({ phase })}
          options={[{ value: 'mid_late', label: 'Mid/Late 14:00+' }, { value: 'early', label: 'Early <14:00' }, { value: 'all', label: 'All' }]} />
        <Select label="Objective" value={f.family} onChange={family => set({ family })} options={[{ value: 'all', label: 'All objectives' }, ...families.map(x => ({ value: x, label: FAMILY[x] }))]} />
        <Select label="Response" value={f.contest} onChange={contest => set({ contest })} options={[{ value: 'all', label: 'All responses' }, ...(['contest', 'give', 'unclear'] as const).map(c => ({ value: c, label: CONTEST[c] }))]} />
        {era === '2025' && <Select label="Patch" value={f.subEra} onChange={subEra => set({ subEra })} options={[{ value: 'all', label: 'All 2025' }, { value: '2025_pre_15_9', label: 'Pre-15.9' }, { value: '2025_post_15_9', label: 'Post-15.9' }]} />}
        <Toggle checked={f.noForced} onChange={noForced => set({ noForced })} title="Drops gives where 3 or more of the conceding team were already dead.">Exclude forced gives (3+ dead)</Toggle>
        <Toggle checked={f.noTruncated} onChange={noTruncated => set({ noTruncated })} title="Drops windows cut short because the game ended within 60 seconds.">Exclude truncated windows</Toggle>
      </div>
      <div className="trades">
        <div className="trades-main">
          <Notes era={era} filters={f} />
          {summary.error ? <Problem message={summary.error} retry={summary.retry} /> : (
            <div className={summary.loading ? 'stale' : undefined} aria-busy={summary.loading}>
              <Headline data={summary.data} era={era} team={team} role={f.role} onRole={role => set({ role })} />
              <div className="scouts">
                <ScoutCard title="Opponent scout" profile={summary.data?.scout} era={era}><strong>{team.name}</strong></ScoutCard>
                <ScoutCard title="Self-scout" profile={summary.data?.self_scout} era={era} same={self === team.team_id}>
                  <TeamPicker label="Self-scout team" teams={meta.teams} value={self} onChange={onSelf} era={era} />
                </ScoutCard>
              </div>
            </div>
          )}
          <Ledger key={JSON.stringify([scope, f.role])} scope={scope} role={f.role} team={team} take={take} onTake={onTake} />
        </div>
        <Replay takeId={take} team={team} meta={meta} />
      </div>
    </main>
  )
}

function Notes({ era, filters: f }: { era: Era; filters: TradeFilters }) {
  const pitFamilies = f.family === 'all' || f.family === 'voidgrubs' || f.family === 'herald'
  const notes: ReactNode[] = []
  if (f.phase === 'mid_late' && (f.family === 'all' || f.family === 'voidgrubs')) notes.push(<>14:00+ hides nearly all <b>Voidgrubs</b>.</>)
  if (era === '2025' && f.subEra === 'all' && pitFamilies) notes.push(<><b>Patch 15.9</b> cut Voidgrubs from two waves to one (6:00 to 8:00) and moved Herald from 16:00 to 15:00.</>)
  notes.push(<><b>Major return</b> means an epic, inhibitor or tower and compares across eras. Plates don’t: 26.1 put them on every lane turret.</>)
  notes.push(<>Response and trade type are <b>inferred</b> from positions and events.</>)
  return <ul className="notes">{notes.map((note, i) => <li key={i}>{note}</li>)}</ul>
}

function Headline({ data, era, team, role, onRole }: { data: Summary | null; era: Era; team: Team; role: Role; onRole: (role: Role) => void }) {
  const card = data?.scout[role], base = data?.baseline
  const baseSwing = base?.avg_gold_diff_delta_60s == null ? null : role === 'taking' ? base.avg_gold_diff_delta_60s : -base.avg_gold_diff_delta_60s
  const gap = card?.major_return.pct != null && base?.major_return.pct != null ? card.major_return.pct - base.major_return.pct : null
  return (
    <section className="headline" aria-label="Key figures">
      <div className="headline-top">
        <Segmented<Role> label="Perspective" value={role} onChange={onRole} options={[{ value: 'conceding', label: 'Objectives given up' }, { value: 'taking', label: 'Objectives taken' }]} />
        {card && <p>{count(card.n)} {role === 'conceding' ? `objectives ${team.name} gave up` : `objectives ${team.name} took`}
          {card.n_total > card.n && <>, {count(card.n_total - card.n)} excluded</>}{card.low_sample && <span className="badge warn">Small sample</span>}</p>}
      </div>
      <div className="kpis">
        <div className="kpi lead">
          <h3>{role === 'conceding' ? 'Major return' : 'Major return allowed'}</h3>
          <p className="value">{pct(card?.major_return)}</p>
          <p><N n={card?.n ?? 0} />{gap !== null && <>, <b>{points(gap)} pts</b></>}</p>
          <p>All teams {pct(base?.major_return)} <N n={base?.n ?? 0} /></p>
        </div>
        <div className="kpi">
          <h3>Avg gold swing, ±60s</h3>
          <p className="value">{signed(card?.avg_gold_swing_for_team ?? null)}</p>
          <p><N n={card?.n ?? 0} />, + is in their favor</p>
          <p>All teams {signed(baseSwing)} <N n={base?.n ?? 0} /></p>
        </div>
        <div className="kpi wide">
          <h3>{role === 'conceding' ? 'How they responded' : 'How opponents responded'} <N n={card?.n ?? 0} /></h3>
          {card && <ResponseSplit rates={card.contest_class} />}
        </div>
        <div className="kpi minor">
          <h3>Any return</h3>
          <p className="value">{pct(card?.any_return)}</p>
          <p><N n={card?.n ?? 0} />, with plates, kills</p>
          <p>{era} only, not cross-era</p>
        </div>
      </div>
    </section>
  )
}

function ScoutCard({ title, profile, era, same, children }: { title: string; profile?: Profile; era: Era; same?: boolean; children: ReactNode }) {
  const row = (label: string, card: RoleCard) => (
    <tr><th scope="row">{label}</th><td>{pct(card.contest_class.contest)}</td><td className="strong">{pct(card.major_return)}</td><td>{signed(card.avg_gold_swing_for_team)}</td><td><N n={card.n} /></td></tr>
  )
  return (
    <section className="scout">
      <header><h2>{title}</h2>{children}</header>
      {same ? <p className="empty">Same team as the scouted one. Pick an opponent in the top bar to compare.</p>
        : profile && profile.conceding.n_total + profile.taking.n_total === 0 ? <p className="empty">No {era} takes in this scope.</p>
        : profile && (
          <><table>
            <thead><tr><td /><th scope="col">Contest</th><th scope="col">Major return</th><th scope="col">Gold swing</th><td /></tr></thead>
            <tbody>{row('Gives up', profile.conceding)}{row('Takes', profile.taking)}</tbody>
          </table><small>In the Takes row, contest and return are the opponents’.</small></>
        )}
    </section>
  )
}

const COLUMNS: { key: SortKey; label: string; first: 'asc' | 'desc' }[] = [
  { key: 'date', label: 'Match', first: 'desc' }, { key: 'clock', label: 'Clock', first: 'asc' }, { key: 'objective', label: 'Objective', first: 'asc' },
  { key: 'contest', label: 'Response', first: 'desc' }, { key: 'return', label: 'Return', first: 'desc' }, { key: 'gold', label: 'Gold swing', first: 'desc' },
]

function Ledger({ scope, role, team, take, onTake }: { scope: Record<string, string | boolean | null>; role: Role; team: Team; take: number | null; onTake: (id: number) => void }) {
  const [sort, setSort] = useState<{ key: SortKey; order: 'asc' | 'desc' }>({ key: 'date', order: 'desc' })
  const [page, setPage] = useState(0)
  const [trade, setTrade] = useState<TradeClass | 'all'>('all')
  const { data, error, loading, retry } = useApi<TakeList>(url('/api/macro/takes', { ...scope, role, trade_class: trade === 'all' ? null : trade, sort: sort.key, order: sort.order, limit: PAGE, offset: page * PAGE }))
  const first = data?.takes[0]?.take_id
  useEffect(() => { if (take === null && first !== undefined && !loading) onTake(first) }, [take, first, loading, onTake])

  const sortBy = (c: typeof COLUMNS[number]) => {
    setPage(0)
    setSort(s => ({ key: c.key, order: s.key !== c.key ? c.first : s.order === 'asc' ? 'desc' : 'asc' }))
  }
  const last = data ? Math.max(0, Math.ceil(data.n / PAGE) - 1) : 0
  return (
    <section className="ledger">
      <header>
        <h2>Trade ledger</h2>{data && <N n={data.n} />}
        <Select label="Trade type" value={trade} onChange={value => { setTrade(value); setPage(0) }}
          options={[{ value: 'all', label: 'All trade types' }, ...(Object.keys(TRADE) as TradeClass[]).filter(t => t !== 'game_end' || !scope.exclude_truncated).map(t => ({ value: t, label: TRADE[t] }))]} />
      </header>
      {error ? <Problem message={error} retry={retry} /> : (
        <div className={`ledger-scroll${loading ? ' stale' : ''}`} aria-busy={loading}>
          <table>
            <thead><tr>{COLUMNS.map(c => (
              <th key={c.key} scope="col" className={c.key} aria-sort={sort.key === c.key ? (sort.order === 'asc' ? 'ascending' : 'descending') : 'none'}>
                <button type="button" onClick={() => sortBy(c)}>{c.label}<i aria-hidden="true">{sort.key === c.key ? (sort.order === 'asc' ? '▲' : '▼') : ''}</i></button>
              </th>
            ))}</tr></thead>
            <tbody>{data?.takes.map(t => <Row key={t.take_id} t={t} team={team} selected={t.take_id === take} onSelect={() => onTake(t.take_id)} />)}</tbody>
          </table>
          {data?.n === 0 && <p className="empty">No takes match these filters.</p>}
        </div>
      )}
      {data && data.n > PAGE && (
        <footer>
          <button type="button" className="button" disabled={page === 0} onClick={() => setPage(p => p - 1)}>Previous</button>
          <span>{count(page * PAGE + 1)}–{count(Math.min(data.n, (page + 1) * PAGE))} of {count(data.n)}</span>
          <button type="button" className="button" disabled={page >= last} onClick={() => setPage(p => p + 1)}>Next</button>
        </footer>
      )}
    </section>
  )
}

function Row({ t, team, selected, onSelect }: { t: TakeRow; team: Team; selected: boolean; onSelect: () => void }) {
  const opponent = t.role === 'taking' ? t.other_team_name : t.team_name
  const swing = t.gold_diff_delta_60s * (t.role === 'taking' ? 1 : -1)
  return (
    <tr className={selected ? 'selected' : undefined} onClick={onSelect}>
      <td className="date"><button type="button" aria-pressed={selected} aria-label={`Replay ${objectiveName(t)} at ${clock(t.clock_s)}, ${team.name} against ${opponent}`}>{opponent}</button><small>{day(t.start_utc)}, game {t.game_no}</small></td>
      <td className="clock">{clock(t.clock_s)}</td>
      <td className="objective"><i className={`gem ${t.family}`} aria-hidden="true" />{objectiveName(t)}</td>
      <td className="contest"><span className={`badge ${t.contest_class}`} title={`${t.enemies_2000} of the conceding team near the pit`}>{CONTEST[t.contest_class]}</span>
        {t.enemies_dead >= 3 && <span className="badge warn" title={t.forced_give ? 'Forced give: 3 or more of the conceding team were already dead.' : 'A fight with 3 or more of the conceding team dead at the take. Not counted as a forced give.'}>{t.forced_give ? 'Forced' : ''} {t.enemies_dead} dead</span>}</td>
      <td className="return"><span>{TRADE[t.trade_class]}{isMajor(t) && <span className="badge major">Major</span>}{!!t.truncated && <span className="badge">Truncated</span>}</span><small>{gains(t) || 'No structures'}, kills {t.conceding_kills}–{t.taking_kills}</small></td>
      <td className="gold">{signed(swing)}</td>
    </tr>
  )
}
