import { useEffect, useId, useMemo, useState } from 'react'
import type { GoldPoint, Meta, Side, TakeDetail, Team, WindowEvent } from './api'
import { useApi } from './api'
import { CONTEST, clock, day, objectiveName, offset, signed, structureName, TRADE } from './format'
import type { Gap } from './trails'
import { advance, findGaps, FROM, gapAt, gapRate, MAP_SIZE, spotAt, TO, toScreen, trail } from './trails'
import { Problem, Segmented } from './ui'

const MAP_VERSIONS = ['16.24.1', '15.24.1']
const TRAIL_S = { short: 15, full: 120, off: 0 }
type TrailMode = keyof typeof TRAIL_S

export function Replay({ takeId, team, meta }: { takeId: number | null; team: Team; meta: Meta }) {
  const { data, error, loading, retry } = useApi<TakeDetail>(takeId === null ? null : `/api/macro/takes/${takeId}`)
  return (
    <aside className={`replay${loading ? ' stale' : ''}`} aria-label="Take replay" aria-busy={loading}>
      {error ? <Problem message={error} retry={retry} /> : data ? <Player key={data.objective_take.take_id} data={data} team={team} meta={meta} />
        : <p className="empty">Pick a row in the ledger to replay the minute before and after it.</p>}
    </aside>
  )
}

/** Same structure hit several times in a row by one team, for example plates, becomes one entry. */
function mergeEvents(events: WindowEvent[]) {
  const merged: (WindowEvent & { times: number })[] = []
  for (const e of events) {
    const previous = merged.findLast(m => m.kind === e.kind && m.target === e.target && m.team_id === e.team_id)
    if (e.kind === 'plate' && previous && e.offset_s - previous.offset_s <= 15) previous.times++
    else merged.push({ ...e, times: 1 })
  }
  return merged
}

function Player({ data, team, meta }: { data: TakeDetail; team: Team; meta: Meta }) {
  const { objective_take: take, game, players, trade_window: trade } = data
  const [t, setT] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState<'5' | '10' | '20'>('10')
  const [mode, setMode] = useState<TrailMode>('short')
  const events = useMemo(() => mergeEvents(data.window_events), [data])
  const gaps = useMemo(() => findGaps(data.window_positions, data.game.duration_s - data.objective_take.clock_s), [data])
  const gap = gapAt(gaps, t)
  const skipping = playing && gap !== null && gapRate(gap, Number(speed)) > Number(speed)

  useEffect(() => {
    if (!playing) return
    let previous = performance.now(), id = 0
    const tick = (now: number) => {
      const seconds = (now - previous) / 1000
      previous = now
      setT(value => advance(value, seconds, Number(speed), gaps))
      id = requestAnimationFrame(tick)
    }
    id = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(id)
  }, [playing, speed, gaps])
  useEffect(() => { if (t >= TO) setPlaying(false) }, [t])

  const sideOf = (teamId: string): Side => teamId === game.blue_team_id ? 'blue' : 'red'
  const nameOf = (teamId: string) => teamId === game.blue_team_id ? game.blue_team_name : game.red_team_name
  const seek = (value: number) => { setPlaying(false); setT(value) }
  const togglePlay = () => { if (!playing && t >= TO) setT(FROM); setPlaying(!playing) }

  const describe = (e: WindowEvent & { times: number }) => {
    if (e.kind === 'kill') return <>killed {players.find(p => p.slot === e.target_slot)?.player_name ?? 'a player'}</>
    if (e.kind === 'epic') return <>took {e.target === 'voidgrubs' ? 'a Voidgrub' : objectiveName({ family: ['baron', 'herald', 'elder'].includes(e.target) ? e.target as 'baron' : ['ruinous', 'voracious', 'thornbound'].includes(e.target) ? 'atakhan' : 'drake', subtype: e.target, count: 1 })}</>
    if (e.kind === 'plate') return <>{e.times > 1 ? `${e.times} plates` : 'plate'} on {structureName(e.target)}</>
    return <>destroyed {structureName(e.target)}</>
  }

  return (
    <>
      <header>
        <h2>{objectiveName(take)} at {clock(take.clock_s)} <small>{day(game.start_utc)}, game {game.game_no}, patch {game.patch}</small></h2>
        <p>{nameOf(take.team_id)} took it. {nameOf(trade.other_team_id)}: <b>{CONTEST[take.contest_class].toLowerCase()}</b> ({take.enemies_2000} near the pit, {take.enemies_dead} dead), {TRADE[trade.trade_class].toLowerCase()}.</p>
        <p className="sides"><span><i className="dot blue" />{game.blue_team_name}</span><span><i className="dot red" />{game.red_team_name}</span></p>
      </header>
      <RiftMap data={data} events={events} t={t} gap={gap} trailS={TRAIL_S[mode]} meta={meta} sideOf={sideOf} />
      <div className="transport">
        <button type="button" className="button primary play" onClick={togglePlay}>{playing ? 'Pause' : 'Play'}</button>
        <output className={skipping ? 'skipping' : undefined}>{offset(t)} <span>{clock(take.clock_s + t)}</span><i title="Fast-forwarding through a stretch without positions">▸▸</i></output>
        <Segmented label="Playback speed" value={speed} onChange={setSpeed} options={[{ value: '5', label: '5×' }, { value: '10', label: '10×' }, { value: '20', label: '20×' }]} />
        <Segmented<TrailMode> label="Movement trails" value={mode} onChange={setMode} options={[{ value: 'short', label: '15s trail', title: 'Trails break at deaths, recalls and teleports.' }, { value: 'full', label: 'Full' }, { value: 'off', label: 'Off' }]} />
      </div>
      <div className="scrub">
        <div className="ticks" aria-hidden="true">
          {gaps.map(g => <b key={g.from} className="gap" style={{ left: `${(g.from - FROM) / (TO - FROM) * 100}%`, width: `${(g.to - g.from) / (TO - FROM) * 100}%` }} />)}
          <i className="tick objective" style={{ left: '50%' }} />
          {events.map(e => <i key={e.seq} className={`tick ${e.kind} ${sideOf(e.team_id)}`} style={{ left: `${(e.offset_s - FROM) / (TO - FROM) * 100}%` }} />)}
        </div>
        <input type="range" min={FROM} max={TO} step={0.5} value={t} onChange={e => seek(Number(e.target.value))} aria-label="Seconds from the take" aria-valuetext={`${offset(t)}, ${clock(take.clock_s + t)} game time${gap ? ', no positions' : ''}`} />
        <div className="scale" aria-hidden="true"><span>{offset(FROM)}</span><span>{offset(-30)}</span><span>Take</span><span>{offset(30)}</span><span>{offset(TO)}</span></div>
      </div>
      <GoldLine points={data.gold_timeline} t={t} sign={team.team_id === take.team_id ? 1 : -1} team={team.name} swing={trade.gold_diff_delta_60s} />
      <ul className="key" aria-label="Map key">
        <li><svg viewBox="-20 -20 40 40"><path className="gold" d="M0-17 17 0 0 17-17 0Z" /></svg>Objective</li>
        <li><svg viewBox="-20 -20 40 40"><rect x="-14" y="-14" width="28" height="28" rx="3" /></svg>Tower</li>
        <li><svg viewBox="-20 -20 40 40"><rect x="-8" y="-8" width="16" height="16" rx="2" /></svg>Plate</li>
        <li><svg viewBox="-20 -20 40 40"><path className="cross" d="M-11-11 11 11M11-11-11 11" /></svg>Kill</li>
        <li>Color: gaining team</li>
        {gaps.length > 0 && <li><b className="gap" />No positions</li>}
      </ul>
      <details className="log" open>
        <summary>Window log <span className="n">{events.length} events</span></summary>
        <ol>
          {[...events.filter(e => e.offset_s < 0), null, ...events.filter(e => e.offset_s >= 0)].map(e => e === null
            ? <li key="take" className="take"><button type="button" onClick={() => seek(0)}><span>Take</span><i className={`dot ${sideOf(take.team_id)}`} /><span>{nameOf(take.team_id)} took {objectiveName(take)}</span></button></li>
            : <li key={e.seq} className={e.offset_s > t ? 'later' : undefined}><button type="button" onClick={() => seek(e.offset_s)}><span>{offset(e.offset_s)}</span><i className={`dot ${sideOf(e.team_id)}`} /><span>{nameOf(e.team_id)} {describe(e)}</span></button></li>)}
        </ol>
      </details>
    </>
  )
}

function RiftMap({ data, events, t, gap, trailS, meta, sideOf }: { data: TakeDetail; events: (WindowEvent & { times: number })[]; t: number; gap: Gap | null; trailS: number; meta: Meta; sideOf: (teamId: string) => Side }) {
  const { objective_take: take, players, window_positions: frames, trail_rules: { step_s: step } } = data
  const [version, setVersion] = useState(0)
  const clip = useId()
  const pit = toScreen(take.x, take.y)
  const spots = players.map(p => ({ p, spot: spotAt(frames, p.slot, step, t) })).sort((a, b) => Number(a.spot?.alive ?? 0) - Number(b.spot?.alive ?? 0))
  return (
    <div className="map">
      <svg viewBox={`0 0 ${MAP_SIZE} ${MAP_SIZE}`} role="img" aria-label={`Summoner's Rift at ${offset(t)} from the take`}>
        <defs><clipPath id={clip}><circle r="21" /></clipPath></defs>
        {version < MAP_VERSIONS.length && <image className="rift" href={`https://ddragon.leagueoflegends.com/cdn/${MAP_VERSIONS[version]}/img/map/map11.png`} width={MAP_SIZE} height={MAP_SIZE} onError={() => setVersion(v => v + 1)} />}
        <g className={`pit ${sideOf(take.team_id)}${t >= 0 ? ' taken' : ''}`} transform={`translate(${pit.x} ${pit.y})`}>
          <circle r="46" /><path d="M0-17 17 0 0 17-17 0Z" />
        </g>
        {trailS > 0 && players.map(p => trail(frames, p.slot, step, trailS === TRAIL_S.full ? FROM : t - trailS, t).map((line, i) => {
          const at = line.map(q => toScreen(q.x, q.y))
          return <polyline key={`${p.slot}-${i}`} className={`trail ${p.side}`} points={at.map(q => `${q.x.toFixed(1)},${q.y.toFixed(1)}`).join(' ')} />
        }))}
        {events.map(e => {
          const at = toScreen(e.x, e.y)
          return <g key={e.seq} className={`pin ${e.kind} ${sideOf(e.team_id)}${e.offset_s > t ? ' later' : ''}`} transform={`translate(${at.x} ${at.y})`}>
            {e.kind === 'kill' ? <path d="M-10-10 10 10M10-10-10 10" /> : e.kind === 'tower' ? <rect x="-14" y="-14" width="28" height="28" rx="3" />
              : e.kind === 'plate' ? <rect x="-8" y="-8" width="16" height="16" rx="2" /> : <path d="M0-19 19 0 0 19-19 0Z" />}
          </g>
        })}
        {spots.map(({ p, spot }) => {
          if (!spot) return null
          const at = toScreen(spot.x, spot.y)
          return <g key={p.slot} className={`champion ${p.side}${spot.alive ? '' : ' dead'}${gap ? ' held' : ''}`} transform={`translate(${at.x.toFixed(1)} ${at.y.toFixed(1)})`}>
            <title>{`${p.player_name}, ${p.champion}${spot.alive ? '' : ' (dead)'}${gap ? ' (last known spot)' : ''}`}</title>
            <circle r="24" />
            {p.icon_key ? <image href={meta.champions.icon_url.replace('{key}', p.icon_key)} x="-23" y="-23" width="46" height="46" clipPath={`url(#${clip})`} /> : <text>{p.champion.slice(0, 2)}</text>}
          </g>
        })}
      </svg>
      {gap && <p className="gap-note">{gap.reason === 'ended' ? `Game ended at ${clock(data.game.duration_s)}.` : `No GRID positions (~${gap.to - gap.from}s gap).`} Icons show {gap.reason === 'before' ? 'first' : 'last'} known spots.</p>}
    </div>
  )
}

/** Gold lead of the selected team on the scrubber's own time axis. */
function GoldLine({ points, t, sign, team, swing }: { points: GoldPoint[]; t: number; sign: 1 | -1; team: string; swing: number }) {
  const [hover, setHover] = useState<number | null>(null)
  const line = points.map(p => ({ t: p.offset_s, gold: p.gold_diff_taking * sign }))
  const at = (x: number) => {
    const i = line.findIndex(p => p.t >= x)
    if (i === -1) return line.at(-1)?.gold ?? null
    if (i === 0) return line[0].gold
    const [a, b] = [line[i - 1], line[i]]
    return a.gold + (b.gold - a.gold) * (x - a.t) / (b.t - a.t)
  }
  if (line.length < 2) return <p className="empty gold-line">No gold snapshots around this take.</p>
  const inside = [{ t: Math.max(FROM, line[0].t), gold: at(Math.max(FROM, line[0].t))! }, ...line.filter(p => p.t > FROM && p.t < TO), { t: Math.min(TO, line.at(-1)!.t), gold: at(Math.min(TO, line.at(-1)!.t))! }]
  const values = inside.map(p => p.gold)
  const middle = (Math.max(...values) + Math.min(...values)) / 2, half = Math.max(400, (Math.max(...values) - Math.min(...values)) / 2) * 1.2
  const x = (s: number) => (s - FROM) / (TO - FROM) * 100, y = (gold: number) => 50 - (gold - middle) / half * 50
  const now = hover ?? t
  return (
    <figure className="gold-line">
      <figcaption>{team} gold lead <b>{signed(at(now))}</b> at {offset(now)}<span>±60s swing <b>{signed(swing * sign)}</b></span></figcaption>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true" onPointerLeave={() => setHover(null)}
        onPointerMove={e => { const box = e.currentTarget.getBoundingClientRect(); setHover(Math.max(FROM, Math.min(TO, FROM + (e.clientX - box.left) / box.width * (TO - FROM)))) }}>
        {Math.abs(middle) < half && <line className="zero" x1="0" x2="100" y1={y(0)} y2={y(0)} />}
        <line className="take" x1="50" x2="50" y1="0" y2="100" />
        <polyline points={inside.map(p => `${x(p.t)},${y(p.gold)}`).join(' ')} />
        <line className="now" x1={x(now)} x2={x(now)} y1="0" y2="100" />
      </svg>
    </figure>
  )
}
