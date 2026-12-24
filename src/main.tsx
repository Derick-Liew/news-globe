import { createRoot } from 'react-dom/client'
import '@fontsource-variable/schibsted-grotesk'
import 'maplibre-gl/dist/maplibre-gl.css'
import './style.css'
import App from './App'
createRoot(document.getElementById('root')!).render(<App />)
