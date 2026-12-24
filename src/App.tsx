import { useEffect, useMemo, useRef, useState } from 'react'
import { createGlobe, type Globe } from './globe'
import { COLORS, MEANING, TOPICS, hourKey, hourStart, hourText, loadHour, loadHours, loadLatest, localDate, myTime, placeTime, top, type Feed, type NewsEvent } from './news'

type Phase = 'home' | 'flying' | 'reading'

function Badge({ e }: { e: NewsEvent }) {
  return <span className="badge" style={{ color: COLORS[e.label] }}><i />{e.label}</span>
}

function Card({ e, onClose }: { e: NewsEvent; onClose: () => void }) {
  const there = placeTime(e)
  const [all, setAll] = useState(false)
  const list = all ? e.sources : e.sources.slice(0, 5)
  return (
    <article className="card" aria-label={e.title}>
      <button className="back" onClick={onClose}>Back to Earth</button>
      <p className="where">{e.place}{e.precision === 'country' && <small> (exact place not known)</small>}</p>
      <h2>{e.title}</h2>
      <div className="verdict"><Badge e={e} /><p>{MEANING[e.label]}</p></div>
      <dl>
        {there && <div><dt>First reported, time there</dt><dd>{there}</dd></div>}
        <div><dt>First reported, your time</dt><dd>{myTime(e.first)}</dd></div>
        <div><dt>Covered by</dt><dd>{e.outlets} outlets, {e.reports} different headlines</dd></div>
      </dl>
      <h3>Read it at the source</h3>
      <ul className="sources">
        {list.map(s => (
          <li key={s.url}><a href={s.url} target="_blank" rel="noopener noreferrer">
            <b>{s.name}{s.trusted && <em>Trusted newsroom</em>}</b><span>{s.title}</span>
          </a></li>
        ))}
      </ul>
      {e.sources.length > 5 && !all && <button className="more" onClick={() => setAll(true)}>Show {e.sources.length - 5} more sources</button>}
    </article>
  )
}

export default function App() {
  const [feed, setFeed] = useState<Feed | null>(null)
  const [error, setError] = useState('')
  const [latest, setLatest] = useState<Feed | null>(null)
  const [hours, setHours] = useState<string[]>([])
  const [time, setTime] = useState<{ date: string; hour: number } | null>(null) // null = now
  const [country, setCountry] = useState('')
  const [topic, setTopic] = useState('All')
  const [open, setOpen] = useState(false)
  const [picked, setPicked] = useState<NewsEvent | null>(null)
  const [phase, setPhase] = useState<Phase>('home')
  const [globe, setGlobe] = useState<Globe | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const pickRef = useRef<(id: number) => void>(() => {})
  const drag = useRef<number | null>(null)

  // Load the news at the start, and again when the app is reopened after 10 minutes.
  useEffect(() => {
    let at = 0
    const refresh = () => {
      if (document.hidden || Date.now() - at < 600_000) return
      at = Date.now()
      loadLatest().then(setLatest).catch(() => { at = 0; setError('The news could not be loaded. Check your internet, then open the app again.') })
      loadHours().then(setHours).catch(() => {})
    }
    refresh()
    document.addEventListener('visibilitychange', refresh)
    return () => document.removeEventListener('visibilitychange', refresh)
  }, [])

  const key = time && hourKey(time.date, time.hour)
  useEffect(() => {
    if (!key) { if (latest) { setFeed(latest); setError('') } return }
    let old = false
    setFeed(null); setError('')
    loadHour(key).then(f => { if (!old) setFeed(f) }).catch(() => { if (!old) setError('No news is saved for that hour. Try another one.') })
    return () => { old = true }
  }, [key, latest])

  useEffect(() => {
    let gone = false, made: Globe | undefined
    const wide = () => innerWidth >= 900
    const pad = () => wide() ? { top: 0, bottom: 0, left: 420, right: 0 } : { top: 60, bottom: Math.round(innerHeight * 0.4), left: 0, right: 0 }
    createGlobe(box.current!, pad, id => pickRef.current(id))
      .then(g => { if (gone) g.destroy(); else { made = g; setGlobe(g) } })
      .catch(() => setError('This phone could not draw the Earth. The news list still works.'))
    return () => { gone = true; made?.destroy() }
  }, [])

  const events = useMemo(() => top(feed?.events ?? [], topic, country), [feed, topic, country])
  const countries = useMemo(() => [...new Set((feed?.events ?? []).map(e => e.country))].sort(), [feed])
  const saved = useMemo(() => new Set(hours), [hours])
  const pickNow = () => {
    const d = hourStart(hours[hours.length - 1])
    setTime({ date: localDate(d), hour: d.getHours() }); setOpen(true)
  }
  useEffect(() => { globe?.show(events) }, [globe, events])

  const pick = (e: NewsEvent) => {
    setOpen(false); setPicked(e)
    if (!globe) return setPhase('reading')
    setPhase('flying')
    history.pushState({ card: true }, '')
    globe.flyTo(e, () => setPhase('reading'))
  }
  pickRef.current = id => { const e = events.find(x => x.id === id); if (e && phase === 'home') pick(e) }

  // The phone's back button returns to the Earth instead of closing the app.
  useEffect(() => {
    const back = () => { setPhase('home'); setPicked(null); globe?.home() }
    addEventListener('popstate', back)
    return () => removeEventListener('popstate', back)
  }, [globe])
  const close = () => { if (history.state?.card) history.back(); else { setPhase('home'); setPicked(null) } }

  return (
    <main className={phase}>
      <div className="globe" ref={box} />
      <header><h1>News Globe</h1>{feed && <p>{time ? `${myTime(feed.from)}, your time` : `News up to ${myTime(feed.to)}`}</p>}</header>
      {phase === 'flying' && picked && (
        <button className="skip" onClick={() => globe?.skip()}><strong>{picked.place}</strong><span>Tap to skip</span></button>
      )}
      {phase === 'home' && (
        <section className={open ? 'sheet open' : 'sheet'}>
          <button className="handle" aria-expanded={open} aria-label={open ? 'Show less news' : 'Show more news'}
            onPointerDown={e => { drag.current = e.clientY; e.currentTarget.setPointerCapture(e.pointerId) }}
            onPointerUp={e => { const d = e.clientY - (drag.current ?? e.clientY); drag.current = null; setOpen(Math.abs(d) < 8 ? !open : d < 0) }}
            onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpen(!open) } }}><i /></button>
          <h2>{time ? `Most covered, ${hourText(time.hour)}` : 'Most covered in the last day'}</h2>
          <div className="search">
            <select aria-label="Country" value={country} onChange={e => setCountry(e.target.value)}>
              <option value="">All countries</option>
              {country && !countries.includes(country) && <option>{country}</option>}
              {countries.map(c => <option key={c}>{c}</option>)}
            </select>
            {hours.length > 0 && (time
              ? <button onClick={() => setTime(null)}>Back to now</button>
              : <button onClick={pickNow}>Pick date and hour</button>)}
            {time && <>
              <input type="date" aria-label="Date" value={time.date} min={localDate(hourStart(hours[0]))} max={localDate(hourStart(hours[hours.length - 1]))}
                onChange={e => e.target.value && setTime({ ...time, date: e.target.value })} />
              <select aria-label="Hour, your time" value={time.hour} onChange={e => setTime({ ...time, hour: +e.target.value })}>
                {Array.from({ length: 24 }, (_, h) => <option key={h} value={h} disabled={!saved.has(hourKey(time.date, h))}>{hourText(h)}</option>)}
              </select>
            </>}
          </div>
          <nav>{['All', ...TOPICS].map(t => <button key={t} aria-pressed={t === topic} onClick={() => setTopic(t)}>{t}</button>)}</nav>
          {error && <p className="note">{error}</p>}
          {!feed && !error && <p className="note">Loading news…</p>}
          {feed && !error && !events.length && <p className="note">No {topic === 'All' ? '' : topic.toLowerCase() + ' '}news found{country && ` for ${country}`} at this time.</p>}
          {!error && <ol>{events.map((e, i) => (
            <li key={e.id}><button onClick={() => pick(e)}>
              <b className="rank">{i + 1}</b>
              <span className="what"><strong>{e.title}</strong><small>{e.place}</small><small><Badge e={e} /> {e.outlets} outlets</small></span>
            </button></li>
          ))}</ol>}
        </section>
      )}
      {phase === 'reading' && picked && <Card e={picked} onClose={close} />}
    </main>
  )
}
