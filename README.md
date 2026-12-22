# HomeDash on Vercel

A serverless function renders the wall dashboard (clock + Copenhagen weather)
as a PNG on every request. No phone, no local network.

- `/kindle.png`  -> rotated for the Kindle panel (1264x1680)
- `/kindle.png?rot=ccw` -> rotate the other way (if mounted the other side)
- `/kindle.png?rot=none` -> landscape preview (1680x1264)
- `&lead=N` -> show the clock N seconds ahead (0-55), so a Kindle that
  fetches a few seconds before the minute turns shows the new minute on time
- `?refresh=1` -> fetch the weather now instead of waiting for the 30-minute
  cache (at most once a minute); the Kindle picks it up on its next pull

Weather: Open-Meteo, the mean of three models (DMI, ICON, ECMWF) in one call,
cached for 30 minutes per warm instance; the current values are interpolated
between the hourly points on every request. Feels like is the wind chill of
the mean temperature and wind. Sunrise and sunset come from the same call
(computed locally only when MET Norway is standing in). The free Open-Meteo API is limited per IP (about
10,000 calls a day) and Vercel shares IPs: if it fails, MET Norway is used and
the panel shows "(MET)" after the update time. To use the paid Open-Meteo API,
set `OPEN_METEO_API_KEY` in the Vercel project. MET's terms ask for a
User-Agent with a contact: set `MET_USER_AGENT`, e.g. `HomeDash/1.0 you@example.com`.
Clock: server time in Europe/Copenhagen.

## Deploy (fastest: Vercel CLI)
1. Install the CLI:  `npm i -g vercel`
2. In this folder:   `vercel`   (log in once via the browser, accept defaults)
3. Promote to a stable URL:  `vercel --prod`
4. Your URL is shown, like `https://homedash-xyz.vercel.app`
   Test it: open `https://<your-url>/kindle.png` in a browser.

## Or deploy from GitHub
1. Push this folder to a new GitHub repo.
2. On vercel.com: Add New > Project > import the repo > Deploy.
3. Open `https://<your-url>/kindle.png` to test.

## Point the Kindle at it
Put the `/kindle.png` URL in the Kindle scriptlet's SERVER line.
