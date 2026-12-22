import { useState } from 'react'
import type { CellStats, Champion, Era, Family, Format, GameSlice, Matrix, MatrixCell, Meta, Side, Tag, Team, Watchlist } from './api'
import { url, useApi } from './api'
import { clock, count, FAMILY, month, pct } from './format'
import { ChampionIcon, N, Problem, Segmented } from './ui'

type Games = 'all' | 'game_1' | 'later_games'
const SIDE: Record<Side, string> = { blue: 'Blue side', red: 'Red side' }
const TAGS: Record<Tag, string> = { signature: 'Signature', ban_target: 'Ban Target', flex: 'Same-Game Flex' }

export function PrepLens({ meta, team, era }: { meta: Meta; team: Team; era: Era }) {
  const [format, setFormat] = useState<Format | 'all'>('all')
  const [games, setGames] = useState<Games>('all')
  const chosen = format === 'all' ? null : format
  const matrix = useApi<Matrix>(url('/api/series/matrix', { team_id: team.team_id, era, format: chosen, game_1_vs_later: true }))
  const watch = useApi<Watchlist>(url('/api/series/watchlist', { team_id: team.team_id, era, format: chosen, limit: 50 }))
  // While the next era loads, the previous response has no block for it.
  const block = matrix.data?.eras[era]
  const slice: GameSlice | undefined = games === 'all' ? block : block?.[games]
  return (
    <main>
      <div className="filters">
        <Segmented<Format | 'all'> label="Series format" value={format} onChange={setFormat} options={[{ value: 'all', label: 'All formats' }, { value: 'best-of-1', label: 'Bo1' }, { value: 'best-of-3', label: 'Bo3' }, { value: 'best-of-5', label: 'Bo5' }]} />
        <Segmented<Games> label="Games in the series" value={games} onChange={setGames} options={[{ value: 'all', label: 'All games' }, { value: 'game_1', label: 'Game 1' }, { value: 'later_games', label: 'Games 2+' }]} />
        <p className="hint">The game filter applies to side and pick order. The watchlist always covers whole series.</p>
      </div>
      <div className="prep">
        <div className={matrix.loading ? 'stale' : undefined} aria-busy={matrix.loading}>
          {matrix.error ? <Problem message={matrix.error} retry={matrix.retry} /> : block && slice && <>
            <section className="panel">
              <header><h2>{block.confounded ? 'Side results' : 'Side and pick order'}</h2><N n={slice.n} />
                <p>{team.name} is {slice.overall.wins}–{slice.overall.losses}, {pct(slice.overall.win_rate)}</p></header>
              {block.confounded && <p className="banner"><b>Blue side and first pick can’t be separated in 2025.</b> The Blue team picked first in every game (n={count(meta.eras.find(e => e.era === '2025')?.n ?? 0)}), so only side results are shown.</p>}
              {slice.n === 0 ? <p className="empty">No games match this format and game filter.</p> : block.confounded ? <SideCells slice={slice} /> : <PickMatrix slice={slice} />}
              {slice.n > 0 && <p className="footnote">The mark on each bar is the all-teams win rate for the same seat. Contest rate is how often {team.name} contested an objective the opponent took, over the whole game.</p>}
            </section>
            {slice.n > 0 && <ObjectiveEdges slice={slice} />}
            {!block.confounded && <PreviousGame block={block} team={team} />}
          </>}
        </div>
        <div className={watch.loading ? 'stale' : undefined} aria-busy={watch.loading}>
          {watch.error ? <Problem message={watch.error} retry={watch.retry} /> : watch.data && <WatchlistPanel data={watch.data} meta={meta} team={team} era={era} />}
        </div>
      </div>
    </main>
  )
}

function WinBar({ stats, side, base }: { stats: CellStats; side?: Side; base?: number | null }) {
  return <div className={`win-bar ${side ?? ''}`} aria-hidden="true"><i style={{ width: `${stats.win_rate.pct ?? 0}%` }} />{base != null && <b style={{ left: `${base}%` }} />}</div>
}

function Cell({ cell }: { cell: MatrixCell }) {
  const contest = cell.objectives.team_response.contest
  if (!cell.n) return <div className={`cell ${cell.side}`}><p className="empty">No games here</p></div>
  return (
    <div className={`cell ${cell.side}`}>
      <p className="record"><strong>{pct(cell.win_rate)}</strong><span>{cell.wins}–{cell.losses}</span><N n={cell.n} />{cell.low_sample && <span className="badge warn">Small sample</span>}</p>
      <WinBar stats={cell} side={cell.side} base={cell.all_teams_win_rate.pct} />
      <dl>
        <div><dt>All teams</dt><dd>{pct(cell.all_teams_win_rate)} <N n={cell.all_teams_win_rate.n} /></dd></div>
        <div><dt>Avg duration</dt><dd>{cell.avg_duration_s == null ? '–' : clock(cell.avg_duration_s)}</dd></div>
        <div><dt>Contest rate</dt><dd>{pct(contest)} <N n={contest.n} /></dd></div>
      </dl>
    </div>
  )
}

const Total = ({ label, stats }: { label: string; stats: CellStats }) => <p className="total">{label} <b>{stats.wins}–{stats.losses}</b> {pct(stats.win_rate)} <N n={stats.n} /></p>

function PickMatrix({ slice }: { slice: GameSlice }) {
  const cell = (side: Side, pick: 'first' | 'second') => slice.matrix.find(c => c.side === side && c.pick === pick)!
  return (
    <div className="matrix">
      <span />
      {(['first', 'second'] as const).map(pick => <div key={pick} className="column-head"><h3>{pick === 'first' ? 'First pick' : 'Second pick'}</h3>{slice.by_pick && <Total label="Either side" stats={slice.by_pick[pick]} />}</div>)}
      {(['blue', 'red'] as const).map(side => [
        <div key={side} className={`row-head ${side}`}><h3>{SIDE[side]}</h3><Total label="" stats={slice.by_side[side]} /></div>,
        <Cell key={`${side}1`} cell={cell(side, 'first')} />, <Cell key={`${side}2`} cell={cell(side, 'second')} />,
      ])}
    </div>
  )
}

function SideCells({ slice }: { slice: GameSlice }) {
  return <div className="side-cells">{slice.matrix.filter(c => c.possible).map(c => <div key={c.side}><h3 className={c.side}>{SIDE[c.side]} <small>always {c.pick} pick</small></h3><Cell cell={c} /></div>)}</div>
}

function ObjectiveEdges({ slice }: { slice: GameSlice }) {
  const { blue, red } = slice.objectives_by_family
  const families = (Object.keys(FAMILY) as Family[]).filter(f => blue[f] || red[f])
  const bar = (side: Side, f: Family) => {
    const s = slice.objectives_by_family[side][f]
    return <><td><div className={`share ${side}`} aria-hidden="true"><i style={{ width: `${s?.takes_by_team.pct ?? 0}%` }} /></div></td><td>{pct(s?.takes_by_team, 0)} <N n={s?.takes_by_team.n ?? 0} /></td></>
  }
  return (
    <section className="panel">
      <header><h2>Share of objectives taken</h2><p>by side, whole game</p></header>
      <table className="edges">
        <thead><tr><td /><th scope="colgroup" colSpan={2}><i className="dot blue" />On Blue side</th><th scope="colgroup" colSpan={2}><i className="dot red" />On Red side</th></tr></thead>
        <tbody>{families.map(f => <tr key={f}><th scope="row">{FAMILY[f]}</th>{bar('blue', f)}{bar('red', f)}</tr>)}</tbody>
      </table>
    </section>
  )
}

function PreviousGame({ block, team }: { block: NonNullable<Matrix['eras'][Era]>; team: Team }) {
  const { after_loss, after_win } = block.previous_game
  return (
    <section className="panel">
      <header><h2>Seat after the previous game</h2><span className="badge">Inferred context</span></header>
      <p className="footnote">Where {team.name} sat after losing or winning the game before. This never proves who held First Selection: GRID doesn’t record it. Covers games 2+ in the chosen format.</p>
      <table className="seats">
        <thead><tr><td /><th scope="col">Blue, 1st</th><th scope="col">Blue, 2nd</th><th scope="col">Red, 1st</th><th scope="col">Red, 2nd</th><th scope="col">Won</th></tr></thead>
        <tbody>{([['After a loss', after_loss], ['After a win', after_win]] as const).map(([label, r]) => (
          <tr key={label}><th scope="row">{label} <N n={r.n} /></th>{r.cells.map(c => <td key={c.side + c.pick}>{pct(c, 0)} <span className="n">{c.count}</span></td>)}<td>{pct(r.win_rate, 0)} <span className="n">{r.wins}</span></td></tr>
        ))}</tbody>
      </table>
    </section>
  )
}

function stint(p: Champion['picked_by'][number]) {
  const [from, to] = [month(p.first_game_utc), month(p.last_game_utc)]
  return `${p.player_name} ${p.n} (${from === to ? from : `${from}–${to}`})`
}

function WatchlistPanel({ data, meta, team, era }: { data: Watchlist; meta: Meta; team: Team; era: Era }) {
  const [everything, setEverything] = useState(false)
  const tagged = data.champions.filter(c => c.tags.length)
  const shown = everything ? data.champions : tagged
  return (
    <section className="panel watchlist">
      <header><h2>Signature and ban-out watchlist</h2><span className="n">n={count(data.n.games)} games, {data.n.series} series</span>
        <button type="button" className="button" aria-pressed={everything} onClick={() => setEverything(!everything)}>{everything ? 'Tagged only' : `Show top ${data.champions.length}`}</button></header>
      <details className="rules"><summary>How champions get their tags</summary>
        <dl>{(Object.keys(TAGS) as Tag[]).map(tag => <div key={tag}><dt><span className={`badge ${tag}`}>{TAGS[tag]}</span></dt><dd>{data.tag_rules[tag]}</dd></div>)}</dl>
        <p>{data.caveats.find(c => c.code === 'fearless')?.text}</p>
        <p><b>Split stint</b> means some of the players who picked it never shared a line-up. The number is each player’s picks; the months are when they played for {team.name} in {era}.</p>
      </details>
      {shown.length === 0 ? <p className="empty">{data.n.games ? 'No champion meets a tag rule in this scope.' : 'No games match this format.'}</p> : (
        <table>
          <thead><tr><th scope="col">Champion</th><th scope="col">Picks</th><th scope="col">Win rate</th><th scope="col">Banned against</th></tr></thead>
          <tbody>{shown.map(c => (
            <tr key={c.champion}>
              <th scope="row"><div className="who"><ChampionIcon meta={meta} iconKey={c.icon_key} name={c.champion} />
                <div><span className="name">{c.champion}{c.tags.map(tag => <span key={tag} className={`badge ${tag}`}>{TAGS[tag]}</span>)}</span>
                  {!c.split_stint && <small>{c.picked_by.length ? c.picked_by.map(p => p.player_name).join(', ') : `Never picked by ${team.name}`}</small>}
                  {c.split_stint && <small className="stint"><b>Split stint.</b> {c.picked_by.map(stint).join(', ')}. They didn’t all play together, so check the current roster.</small>}
                </div></div></th>
              <td>{c.picks.n}</td>
              <td>{c.picks.n ? <>{pct(c.picks.win_rate, 0)} <N n={c.picks.n} /></> : '–'}</td>
              <td><div className="ban"><div aria-hidden="true"><i style={{ width: `${c.bans_against.series_rate.pct ?? 0}%` }} /></div><span>{pct(c.bans_against.series_rate, 0)}</span></div><small className="n">{c.bans_against.series_rate.count} of {data.n.series} series</small></td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </section>
  )
}
