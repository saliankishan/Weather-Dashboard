# Weather Dashboard (Flask + OpenWeather)

Search a city for current conditions, a 5-day forecast and a map; compare two
cities; browse and manage your search history. °C / °F everywhere.

## Run it

```bash
pip install -r requirements.txt
export OPENWEATHER_API_KEY="your_key_here"   # optional, a demo key is built in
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
