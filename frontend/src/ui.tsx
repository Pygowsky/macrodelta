import type { ReactNode } from 'react'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import type { Contest, Era, Meta, Rate, Team } from './api'
import { CONTEST, count, pct } from './format'

export const N = ({ n }: { n: number }) => <span className="n">n={count(n)}</span>

export function Segmented<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string; title?: string }[]; onChange: (value: T) => void }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map(o => <button key={o.value} type="button" aria-pressed={o.value === value} title={o.title} onClick={() => onChange(o.value)}>{o.label}</button>)}
    </div>
  )
}

export function Select<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string }[]; onChange: (value: T) => void }) {
  return (
    <label className="select"><span>{label}</span>
      <select value={value} onChange={e => onChange(e.target.value as T)}>{options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
    </label>
  )
}

export function Toggle({ checked, onChange, children, title }: { checked: boolean; onChange: (on: boolean) => void; children: ReactNode; title?: string }) {
  return <label className="toggle" title={title}><input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} />{children}</label>
}

export function Problem({ message, retry }: { message: string; retry: () => void }) {
  return <div className="problem" role="alert"><p>{message}</p><button type="button" className="button" onClick={retry}>Try again</button></div>
}

const ORDER: Contest[] = ['contest', 'unclear', 'give']
/** Contest, unclear and give as one bar, with every value written out below it. */
export function ResponseSplit({ rates }: { rates: Record<Contest, Rate> }) {
  return (
    <div className="split">
      <div className="split-bar" aria-hidden="true">{ORDER.filter(c => rates[c].count).map(c => <i key={c} className={c} style={{ flexGrow: rates[c].count }} title={`${CONTEST[c]}: ${rates[c].count} of ${rates[c].n}`} />)}</div>
      <dl>{ORDER.map(c => <div key={c}><dt><i className={c} />{CONTEST[c]}</dt><dd>{pct(rates[c])} <span className="n">{count(rates[c].count)}</span></dd></div>)}</dl>
    </div>
  )
}

export function ChampionIcon({ meta, iconKey, name, size = 36 }: { meta: Meta; iconKey: string | null; name: string; size?: number }) {
  const [failed, setFailed] = useState(false)
  if (!iconKey || failed) return <span className="champion-icon missing" style={{ width: size, height: size }} aria-hidden="true">{name.slice(0, 2)}</span>
  return <img className="champion-icon" src={meta.champions.icon_url.replace('{key}', iconKey)} width={size} height={size} alt="" loading="lazy" onError={() => setFailed(true)} />
}

export const onlyEra = (team: Team): Era | null => team.availability === 'both' ? null : team.availability === '2025_only' ? '2025' : '2026'

const plain = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

export function TeamPicker({ teams, value, onChange, label, era }: { teams: Team[]; value: string; onChange: (id: string) => void; label: string; era: Era }) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const root = useRef<HTMLDivElement>(null), trigger = useRef<HTMLButtonElement>(null), list = useRef<HTMLUListElement>(null)
  const id = useId()
  const current = teams.find(t => t.team_id === value)
  const shown = useMemo(() => {
    const wanted = plain(query.trim())
    return teams.filter(t => !wanted || plain(`${t.name} ${t.leagues.join(' ')}`).includes(wanted))
  }, [teams, query])

  useEffect(() => {
    if (!open) return
    const close = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])
  useEffect(() => { if (open) list.current?.querySelector('[data-active=true]')?.scrollIntoView({ block: 'nearest' }) }, [open, active])

  const show = () => { setQuery(''); setActive(Math.max(0, teams.findIndex(t => t.team_id === value))); setOpen(true) }
  const pick = (team: Team | undefined) => { if (!team) return; onChange(team.team_id); setOpen(false); trigger.current?.focus() }
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { setOpen(false); trigger.current?.focus() }
    else if (e.key === 'Enter') { e.preventDefault(); pick(shown[active]) }
    else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      setActive(i => Math.min(shown.length - 1, Math.max(0, i + (e.key === 'ArrowDown' ? 1 : -1))))
    } else if (e.key === 'Tab') setOpen(false)
  }

  return (
    <div className="team-picker" ref={root}>
      <button ref={trigger} type="button" className="team-trigger" aria-haspopup="listbox" aria-expanded={open} aria-label={`${label}: ${current?.name ?? 'choose a team'}`} onClick={() => open ? setOpen(false) : show()}>
        <span>{current?.name ?? 'Choose a team'}</span>{current && <EraBadge team={current} era={era} />}<i aria-hidden="true">▾</i>
      </button>
      {open && (
        <div className="team-menu">
          <input autoFocus role="combobox" aria-expanded="true" aria-controls={id} aria-activedescendant={shown[active] && `${id}-${shown[active].team_id}`} aria-label={`Search teams for ${label}`}
            placeholder="Search team or league" value={query} onChange={e => { setQuery(e.target.value); setActive(0) }} onKeyDown={onKey} />
          <ul id={id} ref={list} role="listbox" aria-label={label}>
            {shown.map((t, i) => (
              <li key={t.team_id} id={`${id}-${t.team_id}`} role="option" aria-selected={t.team_id === value} data-active={i === active} onPointerMove={() => setActive(i)} onClick={() => pick(t)}>
                <span>{t.name}<small>{[...new Set(t.leagues.map(l => l.replace(/ (North|South|Cross-Conference)$/, '')))].join(', ')}</small></span><EraBadge team={t} era={era} />
              </li>
            ))}
            {!shown.length && <li className="empty">No team matches “{query}”.</li>}
          </ul>
        </div>
      )}
    </div>
  )
}

function EraBadge({ team, era }: { team: Team; era: Era }) {
  const only = onlyEra(team)
  return only && <span className={`badge era-only${only === era ? '' : ' off'}`}>{only} only</span>
}
