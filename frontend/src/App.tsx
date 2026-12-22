import { useCallback, useEffect, useState } from 'react'
import type { AuthStatus, Era, Meta } from './api'
import { auth, setSignedOutHandler, useApi } from './api'
import { Login } from './Login'
import { PrepLens } from './PrepLens'
import type { TradeFilters } from './TradesLens'
import { DEFAULT_FILTERS, TradesLens } from './TradesLens'
import { onlyEra, Problem, Segmented, TeamPicker } from './ui'

// The opening view compares two different teams, so both scout cards have something to show.
const DEFAULT_SELF = '47351' // Cloud9
const DEFAULT_OPPONENT = '54198' // LYON
type Lens = 'trades' | 'prep'

export const Brand = () => (
  <span className="brand"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 21 20H3Z" /></svg>MacroDelta</span>
)

export function App() {
  const [session, setSession] = useState<AuthStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const check = useCallback(() => { setError(null); auth.status().then(setSession, (e: Error) => setError(e.message)) }, [])
  useEffect(() => {
    setSignedOutHandler(() => setSession({ authenticated: false, auth_required: true }))
    check()
  }, [check])

  if (error) return <main className="boot"><Problem message={error} retry={check} /></main>
  if (!session) return <main className="boot" aria-busy="true"><Brand /></main>
  if (!session.authenticated) return <Login onDone={() => setSession({ authenticated: true, auth_required: true })} />
  return <Gate canLogOut={session.auth_required} onLogOut={() => auth.logout().then(setSession, (e: Error) => setError(e.message))} />
}

function Gate(props: { canLogOut: boolean; onLogOut: () => void }) {
  const { data: meta, error, retry } = useApi<Meta>('/api/meta')
  if (error) return <main className="boot"><Problem message={error} retry={retry} /></main>
  if (!meta) return <main className="boot" aria-busy="true"><Brand /></main>
  return <Workspace meta={meta} {...props} />
}

function readUrl(meta: Meta) {
  const query = new URLSearchParams(location.search)
  const known = (id: string | null, fallback: string) => meta.teams.some(t => t.team_id === id) ? id! : fallback
  return {
    team: known(query.get('team'), DEFAULT_OPPONENT), self: known(query.get('self'), DEFAULT_SELF), era: (query.get('era') === '2025' ? '2025' : '2026') as Era,
    lens: (query.get('lens') === 'prep' ? 'prep' : 'trades') as Lens, take: Number(query.get('take')) || null,
  }
}

function Workspace({ meta, canLogOut, onLogOut }: { meta: Meta; canLogOut: boolean; onLogOut: () => void }) {
  const [view, setView] = useState(() => readUrl(meta))
  const [filters, setFilters] = useState<TradeFilters>(DEFAULT_FILTERS)
  const { team: teamId, self, era, lens, take } = view
  const team = meta.teams.find(t => t.team_id === teamId)!
  const only = onlyEra(team)

  useEffect(() => {
    const query = new URLSearchParams({ team: teamId, self, era, lens, ...(take && { take: String(take) }) })
    history.replaceState(null, '', `?${query}`)
  }, [teamId, self, era, lens, take])

  const setEra = (next: Era) => {
    setView(v => ({ ...v, era: next, take: null }))
    setFilters(f => ({ ...f, subEra: 'all', family: f.family === 'atakhan' && next === '2026' ? 'all' : f.family }))
  }

  return (
    <>
      <header className="topbar">
        <Brand />
        <TeamPicker label="Scouted team" teams={meta.teams} value={teamId} era={era} onChange={id => setView(v => ({ ...v, team: id, take: null }))} />
        <Segmented<Era> label="Rules era" value={era} onChange={setEra} options={[{ value: '2025', label: '2025 Rules' }, { value: '2026', label: '2026 Rules' }]} />
        <nav aria-label="Lenses">
          {([['trades', 'Objective Trades'], ['prep', 'First Selection Prep']] as const).map(([id, label]) =>
            <button key={id} type="button" aria-current={lens === id ? 'page' : undefined} onClick={() => setView(v => ({ ...v, lens: id }))}>{label}</button>)}
        </nav>
        {canLogOut && <button type="button" className="button logout" onClick={onLogOut}>Logout</button>}
      </header>
      {only && only !== era ? (
        <main className="notice">
          <h1>{team.name} has no {era} games in this dataset</h1>
          <p>{team.leagues.includes('LCK') ? 'The dataset has no 2026 LCK games, so LCK teams can only be scouted under 2025 rules.' : `All ${team.games[only]} of its games were played under ${only} rules.`} The two rule sets are never mixed.</p>
          <button type="button" className="button primary" onClick={() => setEra(only)}>Switch to {only} Rules <span className="n">n={team.games[only]} games</span></button>
        </main>
      ) : lens === 'trades' ? (
        <TradesLens meta={meta} team={team} self={self} era={era} filters={filters} onFilters={setFilters} take={take}
          onSelf={id => setView(v => ({ ...v, self: id }))} onTake={id => setView(v => ({ ...v, take: id }))} />
      ) : <PrepLens meta={meta} team={team} era={era} />}
    </>
  )
}
