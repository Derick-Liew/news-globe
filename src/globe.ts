import * as maplibregl from 'maplibre-gl'
import type { Map as MLMap, StyleSpecification, LayerSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { COLORS, type NewsEvent } from './news'

maplibregl.setWorkerUrl(workerUrl)

const EARTH = 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg'
const STREETS = 'https://tiles.openfreemap.org/styles/dark'
const HOME: [number, number] = [70, 18]
const ZOOM = { city: 10.5, region: 6, country: 3.9 }

/** NASA's Earth from far away, fading into OpenFreeMap streets when close. */
async function makeStyle(): Promise<StyleSpecification> {
  let base: StyleSpecification = { version: 8, sources: {}, layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#0b1626' } }] }
  try {
    const r = await fetch(STREETS)
    if (r.ok) base = await r.json()
  } catch { /* no street map: the Earth picture still works */ }
  const isLabel = (l: LayerSpecification) => l.type === 'symbol'
  const isBorder = (l: LayerSpecification) => /boundary/.test(l.id)
  const labels = base.layers.filter(isLabel).map(l => ({
    ...l,
    ...((l as any).layout?.['text-field'] && !/shield|ref|road/.test(l.id) ? { layout: { ...(l as any).layout, 'text-field': ['coalesce', ['get', 'name_en'], ['get', 'name:en'], ['get', 'name:latin'], ['get', 'name']] } } : {}),
    paint: { ...(l as any).paint, 'text-color': '#e4ecf7', 'text-halo-color': 'rgba(3,9,20,.85)', 'text-halo-width': 1.2 },
  })) as LayerSpecification[]
  return {
    ...base,
    projection: { type: 'globe' },
    sky: { 'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 1, 5, 1, 8, 0] },
    sources: { ...base.sources, earth: { type: 'raster', tiles: [EARTH], tileSize: 256, maxzoom: 8, attribution: 'Earth: NASA GIBS' } },
    layers: [
      ...base.layers.filter(l => !isLabel(l) && !isBorder(l)),
      { id: 'earth', type: 'raster', source: 'earth', paint: { 'raster-opacity': ['interpolate', ['linear'], ['zoom'], 6.5, 1, 9, 0], 'raster-saturation': -0.1, 'raster-brightness-max': 0.92 } },
      ...base.layers.filter(isBorder),
      ...labels,
    ],
  }
}

export interface Globe {
  show(events: NewsEvent[]): void
  flyTo(e: NewsEvent, done: () => void): void
  skip(): void
  home(): void
  destroy(): void
}

export async function createGlobe(el: HTMLElement, pad: () => maplibregl.PaddingOptions, onPick: (id: number) => void): Promise<Globe> {
  const style = await makeStyle()
  const homeZoom = () => Math.max(0.3, Math.log2(Math.min(el.clientWidth, el.clientHeight * (innerWidth >= 900 ? 0.95 : 0.62)) / 180))
  const map: MLMap = new maplibregl.Map({ container: el, style, center: HOME, zoom: homeZoom(), attributionControl: false, maxPitch: 0, dragRotate: false })
  map.setPadding(pad())
  map.touchZoomRotate.disableRotation()
  map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: 'News data: <a href="https://www.gdeltproject.org/" target="_blank">GDELT</a>' }), 'top-right')

  // Credits start closed so they don't cover the title; the (i) button opens them.
  map.once('load', () => {
    const c = el.querySelector('.maplibregl-ctrl-attrib')
    c?.classList.remove('maplibregl-compact-show'); c?.removeAttribute('open')
  })

  let spinning = true, resume = 0, last = 0, frame = 0, arrive: (() => void) | null = null, target: NewsEvent | null = null
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches
  const tick = (t: number) => {
    frame = requestAnimationFrame(tick)
    if (t - last < 33) return // 30 pictures a second is smooth and saves battery
    const dt = Math.min(t - last, 100); last = t
    if (!spinning || still || document.hidden || map.isMoving() || map.getZoom() > 3) return
    const c = map.getCenter()
    map.jumpTo({ center: [c.lng + dt * 0.003, c.lat] })
  }
  frame = requestAnimationFrame(tick)
  const pause = () => { spinning = false; clearTimeout(resume); resume = window.setTimeout(() => { if (!target) spinning = true }, 5000) }
  for (const n of ['mousedown', 'touchstart', 'wheel'] as const) map.on(n, pause)

  const ready = new Promise<void>(ok => map.once('load', () => {
    map.addSource('news', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
    const color: any = ['match', ['get', 'label'], ...Object.entries(COLORS).flat(), '#fff']
    const size = (n: number): any => ['*', n, ['get', 'size']]
    map.addLayer({ id: 'glow', type: 'circle', source: 'news', paint: { 'circle-radius': size(20), 'circle-color': color, 'circle-opacity': 0.42, 'circle-blur': 1 } })
    map.addLayer({ id: 'dot', type: 'circle', source: 'news', layout: { 'circle-sort-key': ['*', -1, ['get', 'id']] }, paint: { 'circle-radius': size(5), 'circle-color': color, 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.3 } })
    ok()
  }))

  map.on('click', ev => {
    if (arrive || !map.getLayer('dot')) return
    const { x, y } = ev.point
    const hit = map.queryRenderedFeatures([[x - 18, y - 18], [x + 18, y + 18]], { layers: ['dot'] })
    if (hit.length) onPick(Math.min(...hit.map(f => f.properties.id as number)))
  })

  const view = (e: NewsEvent) => ({ center: [e.lon, e.lat] as [number, number], zoom: ZOOM[e.precision], padding: pad() })
  const finish = () => { const f = arrive; arrive = null; f?.() }
  map.on('moveend', () => { if (arrive && target && Math.abs(map.getZoom() - ZOOM[target.precision]) < 0.05) finish() })

  return {
    async show(events) {
      await ready
      ;(map.getSource('news') as maplibregl.GeoJSONSource).setData({
        type: 'FeatureCollection',
        features: events.map((e, i) => ({
          type: 'Feature', geometry: { type: 'Point', coordinates: [e.lon, e.lat] },
          properties: { id: e.id, label: e.label, size: i < 3 ? 1.5 : i < 10 ? 1.15 : 0.9 },
        })),
      })
    },
    flyTo(e, done) {
      spinning = false; target = e; arrive = done
      map.flyTo({ ...view(e), duration: 3200, curve: 1.3 })
    },
    skip() { if (arrive && target) { const t = target; map.stop(); map.jumpTo(view(t)); finish() } },
    home() {
      arrive = null; target = null
      map.flyTo({ zoom: homeZoom(), center: [map.getCenter().lng, HOME[1]], padding: pad(), duration: 1800 })
      map.once('moveend', () => { if (!target) spinning = true })
    },
    destroy() { cancelAnimationFrame(frame); clearTimeout(resume); map.remove() },
  }
}
