# Weather Dashboard

## Browser version — GitHub Pages

Live demo: https://saliankishan.github.io/Weather-Dashboard/

The `docs/` folder is a standalone HTML/CSS/JavaScript app. No Python server or API key is needed. It includes city search with matching-location choices, current conditions, five daily forecasts, side-by-side comparisons, Celsius/Fahrenheit, maps, optional geolocation, refresh, and filterable/deletable browser history.

Weather is provided by Open-Meteo (free non-commercial endpoint); locations come from GeoNames via Open-Meteo and maps from OpenStreetMap. Forecasts use daily highs/lows, rather than the Flask version’s midday samples. Weather notes are informational, not official warnings.

History stores up to 50 recent locations in localStorage on this browser, not the Flask SQLite database. Location permission is requested only after clicking the location button; coordinates are sent to weather/map providers. The app shows coordinates-based weather as “Your location” rather than reverse-geocoding a city. Internet access is required for live weather and maps; API quotas and outages can affect availability.

Run locally: `python -m http.server 8000 --directory docs`, then open http://localhost:8000. GitHub Actions deploys only `docs/` to Pages. If initial deployment needs setup, choose Settings → Pages → Source → GitHub Actions.

## Original Flask + OpenWeather app

The Python app is preserved and can still run independently.

Search a city for current conditions, a 5-day forecast and a map; compare two
cities; browse and manage your search history. °C / °F everywhere.

## Run it

```bash
pip install -r requirements.txt
export OPENWEATHER_API_KEY="your_key_here"   # required for live OpenWeather requests
python app.py
# open http://localhost:5000
```

The SQLite file `weather.db` is created on first run, and existing databases
from the older version of the app are migrated in place.

## Structure

```
app.py                  routes, OpenWeather client, cache, DB helpers
templates/
  base.html             page shell: top bar, footer, toast
  _macros.html          SVG weather icons, theme classes, navigation
  index.html            search + recent searches
  result.html           current conditions, 5-day forecast, map
  compare.html          two cities side by side
  history.html          filterable, paginated history
  error.html            friendly error page with retry
static/css/app.css      design system (tokens, components, responsive, print)
```

## Routes

| Route | Method | What it does |
| --- | --- | --- |
| `/` | GET | Search page with recent cities |
| `/result` | POST | Current + forecast + map for a city |
| `/api/weather` | GET | JSON current conditions (`?city=&units=`) |
| `/compare` | GET/POST | Two cities side by side |
| `/history` | GET | Paginated history (`?q=&page=&units=`) |
| `/delete/<id>` | POST | Delete one history row |
| `/history/clear` | POST | Delete all history |
| `/get_location` | GET | Reverse-geocode lat/lon → city |

## Notes

- API responses are cached in memory for 5 minutes; the same city searched
  twice within a minute is only logged once.
- Requests time out after 8 seconds and raise typed errors that render the
  error page instead of crashing.
- Set the key via environment variable — don't commit a real key.
