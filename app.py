import os
import sqlite3
from datetime import datetime, timezone
from dotenv import load_dotenv
import requests
from flask import (
    Flask, abort, g, jsonify, redirect, render_template, request, url_for
)
load_dotenv()

# --------------------------------------------------------------------------- #
#  Config
# --------------------------------------------------------------------------- #
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "weather.db")


API_KEY = os.environ.get("OPENWEATHER_API_KEY")
API_BASE = "https://api.openweathermap.org/data/2.5"
TIMEOUT = 8

app = Flask(__name__)

UNITS = {
    "metric": {"sym": "°C", "wind": "m/s", "temp": "C"},
    "imperial": {"sym": "°F", "wind": "mph", "temp": "F"},
}


# --------------------------------------------------------------------------- #
#  Database helpers
# --------------------------------------------------------------------------- #
def get_db():
    """One connection per request, closed automatically at teardown."""
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row  # lets templates use row["city"], not row[1]
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS weather_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            city TEXT,
            latitude REAL,
            longitude REAL,
            temperature REAL,
            humidity INTEGER,
            wind_speed REAL,
            condition TEXT,
            date_time TEXT,
            feels_like REAL,
            units TEXT
        )
        """
    )
    # Migration for databases created by the old version of the app.
    existing = {row[1] for row in conn.execute("PRAGMA table_info(weather_data)")}
    for col, decl in (("feels_like", "REAL"), ("units", "TEXT")):
        if col not in existing:
            conn.execute(f"ALTER TABLE weather_data ADD COLUMN {col} {decl}")
    conn.commit()
    conn.close()


init_db()


# --------------------------------------------------------------------------- #
#  Weather API helpers
# --------------------------------------------------------------------------- #
_CACHE = {}
CACHE_TTL = 300  # seconds


def _cache_get(key):
    hit = _CACHE.get(key)
    if not hit:
        return None
    value, stored_at = hit
    if (datetime.now() - stored_at).total_seconds() > CACHE_TTL:
        _CACHE.pop(key, None)
        return None
    return value


def _cache_set(key, value):
    _CACHE[key] = (value, datetime.now())
    return value


class WeatherError(Exception):
    """Raised when we can't get usable weather data for a city."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _get(path, **params):
    """Fetch and validate an OpenWeather response, with a short in-memory cache."""
    if not API_KEY:
        raise WeatherError(
            "The weather API key is not configured. Please add OPENWEATHER_API_KEY.",
            503,
        )

    params.update({"appid": API_KEY})
    cache_key = (path, tuple(sorted(params.items())))
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        response = requests.get(
            f"{API_BASE}/{path}", params=params, timeout=TIMEOUT
        )
    except requests.Timeout:
        raise WeatherError(
            "The weather service took too long to respond. Please try again.",
            504,
        )
    except requests.RequestException:
        raise WeatherError(
            "Couldn't reach the weather service. Check your connection and try again.",
            503,
        )

    try:
        data = response.json()
    except ValueError:
        raise WeatherError(
            "The weather service returned an unexpected response.", 502
        )

    if not isinstance(data, dict):
        raise WeatherError(
            "The weather service returned an unexpected response.", 502
        )

    # OpenWeather normally includes a cod field; use HTTP status as fallback.
    code = str(data.get("cod", response.status_code))
    if response.status_code >= 400 or code != "200":
        if code == "404":
            raise WeatherError(
                "We couldn't find that city. Check the spelling and try again.",
                404,
            )
        if code == "401":
            raise WeatherError(
                "The weather API key is invalid or not activated yet.", 401
            )
        if code == "429":
            raise WeatherError(
                "Too many requests right now. Please wait a minute and try again.",
                429,
            )
        if response.status_code >= 500:
            raise WeatherError(
                "The weather service is temporarily unavailable. Please try again.",
                503,
            )
        raise WeatherError(
            data.get("message", "Something went wrong fetching the weather."),
            502 if response.status_code >= 400 else 400,
        )

    return _cache_set(cache_key, data)


def normalise_units(value):
    return value if value in UNITS else "metric"


def current_weather(city, units="metric"):
    """Current conditions for a city name."""
    data = _get("weather", q=city, units=units)
    return {
        "city": data.get("name") or city,
        "country": data.get("sys", {}).get("country", ""),
        "lat": data["coord"]["lat"],
        "lon": data["coord"]["lon"],
        "temperature": data["main"]["temp"],
        "feels_like": data["main"].get("feels_like"),
        "temp_min": data["main"].get("temp_min"),
        "temp_max": data["main"].get("temp_max"),
        "humidity": data["main"]["humidity"],
        "pressure": data["main"].get("pressure"),
        "wind_speed": data["wind"]["speed"],
        "wind_deg": data["wind"].get("deg"),
        "condition": data["weather"][0]["description"],
        "main": data["weather"][0]["main"],
        "icon": data["weather"][0]["icon"],
        "visibility": data.get("visibility"),
        "sunrise": data.get("sys", {}).get("sunrise"),
        "sunset": data.get("sys", {}).get("sunset"),
        "timezone": data.get("timezone", 0),
        "units": units,
    }


def build_alert(w):
    """Derive a single headline alert from the current conditions.

    Returns `main`/`icon` in OpenWeather vocabulary so the template can
    render the same SVG icon set used everywhere else.
    """
    t = w["temperature"]
    cond = w["condition"].lower()
    unit = UNITS[w["units"]]["temp"]

    def make(level, title, body, main, icon):
        return {"level": level, "title": title, "body": body, "main": main, "icon": icon}

    if t >= (40 if unit == "C" else 104):
        return make("danger", "Heat alert",
                    f"Temperature is {t:.0f}°{unit}. Stay hydrated and avoid direct sun.",
                    "clear", "01d")
    if "thunder" in cond or "storm" in cond:
        return make("danger", "Storm warning",
                    "Thunderstorms reported nearby. Avoid open areas and stay indoors if you can.",
                    "thunderstorm", "11d")
    if "rain" in cond or "drizzle" in cond:
        return make("warn", "Rain warning",
                    "Rain is falling now — carry an umbrella and allow extra travel time.",
                    "rain", "10d")
    if t <= (0 if unit == "C" else 32):
        return make("warn", "Freezing conditions",
                    "It's at or below freezing. Dress in layers and watch for ice.",
                    "snow", "13d")
    return make("ok", "Conditions normal",
                "No severe weather for this location right now.", w["main"], w["icon"])


def forecast_5day(city, units="metric"):
    """Five daily summaries — one per date, using the reading nearest midday."""
    data = _get("forecast", q=city, units=units)
    by_date = {}
    for item in data.get("list", []):
        date, time = item["dt_txt"].split(" ")
        hour = int(time.split(":")[0])
        # Prefer the ~12:00 reading for a representative daytime temperature.
        if date not in by_date or abs(hour - 12) < abs(by_date[date]["hour"] - 12):
            by_date[date] = {
                "date": date,
                "hour": hour,
                "temp": item["main"]["temp"],
                "temp_min": item["main"].get("temp_min"),
                "temp_max": item["main"].get("temp_max"),
                "condition": item["weather"][0]["description"],
                "icon": item["weather"][0]["icon"],
                "chance": round(item.get("pop", 0) * 100),  # chance of precipitation
            }
    days = sorted(by_date.values(), key=lambda d: d["date"])[:5]
    today = datetime.now().strftime("%Y-%m-%d")
    for d in days:
        d["is_today"] = d["date"] == today
        try:
            d["weekday"] = datetime.strptime(d["date"], "%Y-%m-%d").strftime("%a")
            d["pretty"] = datetime.strptime(d["date"], "%Y-%m-%d").strftime("%d %b")
        except ValueError:
            d["weekday"], d["pretty"] = "", d["date"]
    return days


def wind_direction(deg):
    if deg is None:
        return ""
    dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return dirs[round(deg / 45) % 8]


def save_search(w):
    """Record a search, skipping near-duplicate refreshes of the same city."""
    db = get_db()
    recent = db.execute(
        """SELECT date_time FROM weather_data
           WHERE LOWER(city) = LOWER(?) AND (units = ? OR units IS NULL)
           ORDER BY id DESC LIMIT 1""",
        (w["city"], w["units"]),
    ).fetchone()
    if recent:
        try:
            last = datetime.strptime(recent["date_time"], "%Y-%m-%d %H:%M:%S")
            if (datetime.now() - last).total_seconds() < 60:
                return
        except (TypeError, ValueError):
            pass

    db.execute(
        """INSERT INTO weather_data
           (city, latitude, longitude, temperature, humidity, wind_speed,
            condition, date_time, feels_like, units)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (w["city"], w["lat"], w["lon"], round(w["temperature"], 1), w["humidity"],
         w["wind_speed"], w["condition"],
         datetime.now().strftime("%Y-%m-%d %H:%M:%S"), w["feels_like"], w["units"]),
    )
    db.commit()


# --------------------------------------------------------------------------- #
#  Template filters / globals
# --------------------------------------------------------------------------- #
@app.template_filter("round0")
def round0(value):
    try:
        return f"{float(value):.0f}"
    except (TypeError, ValueError):
        return value


@app.template_filter("round1")
def round1(value):
    try:
        return f"{float(value):.1f}"
    except (TypeError, ValueError):
        return value


@app.template_filter("localtime")
def localtime(ts, offset=0):
    """Convert an API unix timestamp to the city's local wall-clock time."""
    if not ts:
        return "—"
    try:
        return datetime.fromtimestamp(int(ts) + int(offset), tz=timezone.utc).strftime("%H:%M")
    except (ValueError, OSError, TypeError):
        return "—"


@app.context_processor
def inject_globals():
    def unit_url(units):
        """Same page, same params — just a different unit system."""
        args = request.args.to_dict(flat=True)
        args["units"] = units
        try:
            return url_for(request.endpoint, **(request.view_args or {}), **args)
        except Exception:
            return url_for("home", units=units)

    return {
        "unit_url": unit_url,
        "units_label": UNITS[normalise_units(request.args.get("units", "metric"))]["sym"],
        "current_units": normalise_units(request.args.get("units", "metric")),
        "year": datetime.now().year,
    }


# --------------------------------------------------------------------------- #
#  Routes
# --------------------------------------------------------------------------- #
@app.route("/")
def home():
    units = normalise_units(request.args.get("units", "metric"))
    db = get_db()
    recent = db.execute(
        """SELECT city, MAX(date_time) AS last_seen, COUNT(*) AS hits
           FROM weather_data GROUP BY LOWER(city)
           ORDER BY last_seen DESC LIMIT 6"""
    ).fetchall()
    return render_template("index.html", units=units, recent=recent)


@app.route("/result", methods=["POST", "GET"])
def result():
    city = (request.form.get("city") or request.args.get("city") or "").strip()
    units = normalise_units(request.form.get("units") or request.args.get("units"))
    if not city:
        return redirect(url_for("home", units=units))

    try:
        weather = current_weather(city, units)
        forecast = forecast_5day(city, units)
    except WeatherError as err:
        return render_template("error.html", message=err.message, city=city,
                               units=units, code=err.status), err.status

    save_search(weather)
    return render_template(
        "result.html",
        city=weather["city"],
        w=weather,
        forecast=forecast,
        alert=build_alert(weather),
        units=units,
        lat=weather["lat"],
        lon=weather["lon"],
        sym=UNITS[units]["sym"],
        wind_unit=UNITS[units]["wind"],
        wind_dir=wind_direction(weather["wind_deg"]),
        lat_long=f'{weather["lat"]:.4f}, {weather["lon"]:.4f}',
    )


@app.route("/api/weather")
def api_weather():
    """Small JSON API — used by the 'refresh' button so the page needn't reload."""
    city = (request.args.get("city") or "").strip()
    units = normalise_units(request.args.get("units"))
    try:
        w = current_weather(city, units) if city else None
        if w is None:
            return jsonify({"error": "Missing ?city="}), 400
    except WeatherError as err:
        return jsonify({"error": err.message}), err.status
    return jsonify(w)


@app.route("/history")
def history():
    units = normalise_units(request.args.get("units", "metric"))
    q = (request.args.get("q") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))
    per_page = 12

    where, params = "", []
    if q:
        where = "WHERE city LIKE ?"
        params.append(f"%{q}%")

    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM weather_data {where}", params).fetchone()[0]
    rows = db.execute(
        f"SELECT * FROM weather_data {where} ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page],
    ).fetchall()
    stats = db.execute(
        """SELECT COUNT(*) AS searches, COUNT(DISTINCT LOWER(city)) AS cities,
                  ROUND(AVG(temperature), 1) AS avg_temp
           FROM weather_data"""
    ).fetchone()

    pages = max(1, -(-total // per_page))
    return render_template(
        "history.html", rows=rows, q=q, page=page, pages=pages, total=total,
        stats=stats, units=units,
    )


@app.post("/delete/<int:entry_id>")
def delete(entry_id):
    db = get_db()
    cur = db.execute("DELETE FROM weather_data WHERE id = ?", (entry_id,))
    db.commit()
    if cur.rowcount == 0:
        abort(404)
    return redirect(url_for("history", page=request.form.get("page", 1),
                            q=request.form.get("q", "")))


@app.post("/history/clear")
def clear_history():
    db = get_db()
    db.execute("DELETE FROM weather_data")
    db.commit()
    return redirect(url_for("history"))


@app.route("/compare", methods=["GET", "POST"])
def compare():
    units = normalise_units(
        request.form.get("units") if request.method == "POST"
        else request.args.get("units", "metric")
    )
    city1 = city2 = ""
    w1 = w2 = None
    errors = {}

    if request.method == "POST":
        city1 = (request.form.get("city1") or "").strip()
        city2 = (request.form.get("city2") or "").strip()
        for key, city in (("city1", city1), ("city2", city2)):
            if not city:
                errors[key] = "Enter a city name."
                continue
            try:
                result = current_weather(city, units)
                if key == "city1":
                    w1 = result
                else:
                    w2 = result
            except WeatherError as err:
                errors[key] = err.message

    return render_template(
        "compare.html", city1=city1, city2=city2, w1=w1, w2=w2, errors=errors,
        units=units, sym=UNITS[units]["sym"], wind_unit=UNITS[units]["wind"],
    )


@app.route("/get_location")
def get_location():
    """Reverse-geocode coordinates -> city name (used by 'Use my location')."""
    lat, lon = request.args.get("lat"), request.args.get("lon")
    if not lat or not lon:
        return jsonify({"error": "lat and lon are required"}), 400
    try:
        data = _get("weather", lat=lat, lon=lon)
    except WeatherError as err:
        return jsonify({"error": err.message}), err.status
    return jsonify({"city": data.get("name", ""), "country": data.get("sys", {}).get("country", "")})


@app.errorhandler(500)
def server_error(_e):
    return render_template("error.html", message="Something broke on our side. Please try again.", code=500), 500


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", message="That page doesn't exist.", code=404), 404


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
