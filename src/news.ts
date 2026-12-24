import tzlookup from '@photostructure/tz-lookup'

export type Label = 'Confirmed' | 'Developing' | 'Unverified'
export interface Source { name: string; url: string; title: string; trusted: boolean }
export interface NewsEvent {
  id: number; title: string; topic: string; label: Label; country: string; place: string; lat: number; lon: number
  precision: 'city' | 'region' | 'country'; first: string; outlets: number; reports: number; score: number; sources: Source[]
}
export interface Feed { from: string; to: string; articles: number; missingFiles: number; events: NewsEvent[] }

export const TOPICS = ['Conflict', 'Politics', 'Disasters', 'Crime', 'Health', 'Business', 'Science']
export const COLORS: Record<Label, string> = { Confirmed: '#5fe0a0', Developing: '#ffc04d', Unverified: '#a9b4c4' }
export const MEANING: Record<Label, string> = {
  Confirmed: 'Three or more trusted newsrooms reported it separately.',
  Developing: 'Not enough matching reports from trusted newsrooms yet.',
  Unverified: 'No trusted newsroom has reported it yet. Be careful.',
}

const fmt = (iso: string, timeZone?: string) =>
  new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone }).format(new Date(iso))

export const myTime = (iso: string) => fmt(iso)
/** Local time there. Only for a known city or region: big countries have several time zones. */
export function placeTime(e: NewsEvent) {
  if (e.precision === 'country') return null
  try { return fmt(e.first, tzlookup(e.lat, e.lon)) } catch { return null }
}

// Set when building the Android app, so it reads fresh news from the internet. The website reads its own folder.
const ONLINE: string = import.meta.env.VITE_DATA_URL ?? 'data'

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url, { cache: 'no-cache', signal: AbortSignal.timeout(15000) })
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}
/** Fresh news, or the copy saved inside the app when there is no internet. */
export const loadLatest = () => get<Feed>(`${ONLINE}/latest.json`).catch(() => get<Feed>('data/latest.json'))
export const loadHours = () => get<{ hours: string[] }>(`${ONLINE}/index.json`).then(x => x.hours)
export const loadHour = (hour: string) => get<Feed>(`${ONLINE}/hours/${hour}.json`)

const two = (n: number) => String(n).padStart(2, '0')
export const localDate = (d: Date) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
/** The user's date and hour -> the name of the saved UTC hour. */
export const hourKey = (date: string, hour: number) => new Date(`${date}T${two(hour)}:00`).toISOString().slice(0, 13)
export const hourStart = (key: string) => new Date(`${key}:00:00Z`)
export const hourText = (h: number) => `${two(h)}:00 to ${two((h + 1) % 24)}:00`

/** Top 20. With all countries showing, one country gets at most 2 places. */
export function top(events: NewsEvent[], topic: string, country: string) {
  const per: Record<string, number> = {}
  return events.filter(e => (topic === 'All' || e.topic === topic) && (!country || e.country === country)
    && (country || (per[e.country] = (per[e.country] ?? 0) + 1) <= 2)).slice(0, 20)
}
