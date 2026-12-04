"""
Global Retail Supply Chain & Inventory Intelligence Platform
Flask REST API for a Microsoft Fabric Eventstream HTTP source.

Install:
    pip install -r requirements.txt

Run locally:
    python Connection_API.py

Test:
    http://127.0.0.1:8000/health
    http://127.0.0.1:8000/api/retail/events?count=10

Production (behind HTTPS):
    gunicorn -w 2 -b 0.0.0.0:8000 Connection_API:app        # Linux/macOS
    waitress-serve --port=8000 Connection_API:app            # Windows

For Fabric:
    Configure the HTTP source to GET
        https://YOUR-PUBLIC-HOST/api/retail/events?count=100
    If API_KEY is set, add the request header   x-api-key: YOUR_API_KEY
    Set the response data JSON pointer to       /events

Optional .env settings:
    API_KEY, DEFAULT_EVENT_COUNT, MAX_EVENT_COUNT, PORT,
    PRODUCT_POOL_SIZE, CUSTOMER_POOL_SIZE, CATALOG_SEED,
    GENERATOR_SEED  (leave unset in production: a fixed value replays the
                     same event IDs after every restart)
"""

import hmac
import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import Flask, abort, jsonify, request
from werkzeug.exceptions import HTTPException

from generator import DEFAULT_CATALOG_SEED, RetailDataGenerator

load_dotenv()


def _env_int(name, default, minimum=None):
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise RuntimeError(f"{name} must be an integer, got {raw!r}.") from None
    if minimum is not None and value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}, got {value}.")
    return value


API_KEY = os.getenv("API_KEY", "").strip()
DEFAULT_EVENT_COUNT = _env_int("DEFAULT_EVENT_COUNT", 25, minimum=1)
MAX_EVENT_COUNT = _env_int("MAX_EVENT_COUNT", 500, minimum=1)
PORT = _env_int("PORT", 8000, minimum=1)

generator = RetailDataGenerator(
    seed=_env_int("GENERATOR_SEED", None),
    catalog_seed=_env_int("CATALOG_SEED", DEFAULT_CATALOG_SEED),
    product_pool_size=_env_int("PRODUCT_POOL_SIZE", 200, minimum=10),
    customer_pool_size=_env_int("CUSTOMER_POOL_SIZE", 500, minimum=10),
)

app = Flask(__name__)
app.json.sort_keys = False  # keep column order as generated (Flask >= 2.2)


# ---------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------

def check_api_key():
    """Require x-api-key only when API_KEY is configured."""
    if not API_KEY:
        return
    supplied = request.headers.get("x-api-key", "")
    if not hmac.compare_digest(supplied.encode("utf-8"), API_KEY.encode("utf-8")):
        abort(401, description="Missing or invalid API key.")


# ---------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------

@app.get("/")
def home():
    return jsonify({
        "service": "Global Retail Supply Chain API",
        "status": "running",
        "endpoints": {
            "health": "/health",
            "events": "/api/retail/events?count=25",
        },
    })


@app.get("/health")
def health():
    return jsonify({
        "status": "healthy",
        "service": "retail-supply-chain-api",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


@app.get("/api/retail/events")
def get_retail_events():
    check_api_key()

    raw_count = request.args.get("count", str(DEFAULT_EVENT_COUNT))
    try:
        count = int(raw_count)
    except ValueError:
        abort(400, description="count must be an integer.")

    if count < 1 or count > MAX_EVENT_COUNT:
        abort(400, description=f"count must be between 1 and {MAX_EVENT_COUNT}.")

    events = generator.generate_batch(count)

    return jsonify({
        "source": "Global Retail Supply Chain & Inventory Intelligence Platform",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(events),
        "events": events,
    })


# ---------------------------------------------------------------------
# JSON errors for every HTTP error (400, 401, 404, 405, 500, ...)
# ---------------------------------------------------------------------

@app.errorhandler(HTTPException)
def handle_http_error(error):
    return jsonify({"error": error.name, "message": error.description}), error.code


if __name__ == "__main__":
    # Development server only. Use gunicorn/waitress behind HTTPS in production.
    app.run(host="0.0.0.0", port=PORT, debug=False)