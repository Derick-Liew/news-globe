# News Globe (test version)

- `npm run news` collects the last 24 hours of world news and any missing past hours into `public/data/`.
- `npm run dev -- --port 5199` starts the preview: http://localhost:5199 or http://localhost:5199/phone.html (phone size).
- `npm run apk` builds `NewsGlobe.apk`. Set `VITE_DATA_URL` to the online news folder first, or the news inside stays frozen.
- `.github/workflows/news.yml` is the free server: GitHub runs it about every 30 minutes and publishes the site.

Ranking = different headlines from different outlets + trusted newsrooms, halved every 12 hours. It is "most covered", not "most viewed".
Labels are set by fixed rules in `collector/collect.py` (`build`). The trusted newsroom list is there too (`TRUSTED`).
Credits: GDELT, NASA GIBS, OpenFreeMap / OpenMapTiles / OpenStreetMap.
