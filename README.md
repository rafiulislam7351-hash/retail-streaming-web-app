# Global Retail Supply Chain Event Generator

A Python/Faker generator of realistic retail supply chain events, with a Flask REST API that
Microsoft Fabric Eventstream can poll through its **HTTP source**.

- `Data.py` prints or saves generated events from the command line.
- `Connection_API.py` serves the same events over HTTP at `/api/retail/events`.
- `generator.py` holds all the generation logic, so both programs always produce identical data.
- `Dockerfile` packages the API and its dependencies into an isolated container image, with Gunicorn serving the Flask app.

## Contents

- [Project structure](#project-structure)
- [Quick start (after cloning)](#quick-start-after-cloning)
- [Using the CLI](#using-the-cli)
- [Using the API](#using-the-api)
- [Running with Docker](#running-with-docker)
- [Configuration (.env)](#configuration-env)
- [Connecting Microsoft Fabric](#connecting-microsoft-fabric)
- [Deploying](#deploying)
- [About the generated data](#about-the-generated-data)
- [Troubleshooting](#troubleshooting)
- [Security notes](#security-notes)

## Project structure

```
.
├── generator.py        # Shared generator (catalog, rules, record builder)
├── Data.py             # Command-line wrapper
├── Connection_API.py   # Flask API wrapper for Fabric
├── requirements.txt    # Python dependencies
├── Dockerfile          # Builds the isolated API container image
├── .dockerignore       # Recommended: excludes local files and secrets from the build context
├── .env.example        # Template for your own .env (copy it)
├── .gitignore          # Keeps .env and local files out of Git
└── README.md
```

## Quick start (after cloning)

You need **Python 3.9 or newer** and **Git**.

### 1. Clone the repository

```bash
git clone https://github.com/YOUR-USERNAME/YOUR-REPO.git
cd YOUR-REPO
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it:

```bash
# Windows (PowerShell or Command Prompt)
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

If PowerShell blocks activation, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Create your `.env` file (optional but recommended)

The `.env` file is not in the repository because it holds secrets. Create your own from the template:

```bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

Generate an API key and paste it as the value of `API_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

You can skip this step to run with defaults and no API key, which is fine for local testing only.

### 5. Run it

```bash
python Data.py --count 5          # sample events in the terminal
python Connection_API.py          # start the API on http://127.0.0.1:8000
```

Open `http://127.0.0.1:8000/health` in a browser. You should see `"status": "healthy"`.

## Using the CLI

```bash
python Data.py                                      # 10 records to the screen
python Data.py --count 100                          # 100 records
python Data.py --count 100 --seed 7                 # reproducible output
python Data.py --count 1000 --output events.jsonl   # one JSON object per line
python Data.py --count 100 --output events.json     # a JSON array
```

| Option | Meaning |
|---|---|
| `--count` | Number of records (default 10) |
| `--seed` | Seed for the event randomness (same seed gives the same events) |
| `--output` | File to write. `.jsonl` writes one object per line, anything else writes a JSON array |

## Using the API

| Endpoint | Description |
|---|---|
| `GET /` | Service info |
| `GET /health` | Health check |
| `GET /api/retail/events?count=25` | Returns freshly generated events (requires `x-api-key` if `API_KEY` is set) |

Response shape of `/api/retail/events`:

```json
{
  "source": "Global Retail Supply Chain & Inventory Intelligence Platform",
  "generated_at": "2026-12-04T10:00:00+00:00",
  "count": 25,
  "events": [ { "event_id": "...", "order_status": "Delivered", "...": "..." } ]
}
```

`count` must be between 1 and `MAX_EVENT_COUNT` (default 500). Errors come back as JSON,
for example `{"error": "Unauthorized", "message": "Missing or invalid API key."}`.

Test with a key:

```bash
curl -H "x-api-key: YOUR_API_KEY" "http://127.0.0.1:8000/api/retail/events?count=3"
```

## Running with Docker

Docker packages the Flask API and its dependencies into an image. Running that image creates a
container, keeping the application process and its runtime environment isolated from the host
machine. The API remains available on port `8000`.

### 1. Build the Docker image

Run this command from the project root, where the `Dockerfile` is located:

```bash
docker build -t retail-event-generator:latest .
```

- `docker build` builds an image using the instructions in the `Dockerfile`.
- `-t retail-event-generator:latest` assigns the image a name and tag.
- `.` sends the current project directory as the build context.

### 2. Create and start a container

If you created a `.env` file, use:

```bash
docker run -d \
  --name retail-events-api \
  -p 8000:8000 \
  --env-file .env \
  retail-event-generator:latest
```

If you are not using a `.env` file, omit `--env-file .env`:

```bash
docker run -d \
  --name retail-events-api \
  -p 8000:8000 \
  retail-event-generator:latest
```

Here, `-d` runs the container in the background, `--name` gives it a convenient name, and
`-p 8000:8000` maps port `8000` on the host to port `8000` in the container.

If your `Dockerfile` does not already define the Gunicorn startup command, configure it to start
the Flask application with a production WSGI server. For example:

```dockerfile
CMD ["gunicorn", "-w", "2", "-b", "0.0.0.0:8000", "Connection_API:app"]
```

The module and application names above match this project's `Connection_API.py` Flask app.
The container must listen on `0.0.0.0`, not `127.0.0.1`, so Docker can publish the port.

### 3. Check the container

```bash
docker ps
docker logs -f retail-events-api
```

The first command lists running containers. The second follows the container's application logs.
You can also test the API from your host machine:

```bash
curl http://localhost:8000/health
curl "http://localhost:8000/api/retail/events?count=5"
```

If `API_KEY` is configured, include it in the request:

```bash
curl -H "x-api-key: YOUR_API_KEY" \
  "http://localhost:8000/api/retail/events?count=5"
```

### 4. Stop and remove the container

```bash
docker stop retail-events-api
docker rm retail-events-api
```

The image remains available after removing the container. To list local images:

```bash
docker images
```

To remove the image when it is no longer needed:

```bash
docker rmi retail-event-generator:latest
```

### Example container logs

The following screenshot shows Gunicorn starting inside the container, listening on port `8000`,
and booting two worker processes. The later `TERM` signal and graceful shutdown indicate that the
process was stopped; they do not, by themselves, indicate an application startup failure.

![Docker container logs showing Gunicorn startup and graceful shutdown](docs/images/docker-container-logs.webp)

## Configuration (.env)

Only `Connection_API.py` reads `.env`. Every setting is optional. Use no spaces around `=` and no quotes.

| Variable | Description | Default |
|---|---|---|
| `API_KEY` | If set, callers must send header `x-api-key`. Empty means the API is open. | empty |
| `DEFAULT_EVENT_COUNT` | Events returned when `count` is not given | 25 |
| `MAX_EVENT_COUNT` | Largest `count` allowed | 500 |
| `PORT` | Port to listen on | 8000 |
| `PRODUCT_POOL_SIZE` | Number of distinct products in the catalog | 200 |
| `CUSTOMER_POOL_SIZE` | Number of distinct customers in the catalog | 500 |
| `CATALOG_SEED` | Seed for the fixed catalog. Keep the same value so IDs stay stable | 42 |
| `GENERATOR_SEED` | Seeds event randomness. **Leave unset in production**, otherwise every restart repeats the same event IDs | unset |

Restart the API after changing `.env`. When you deploy to a hosting service, set these as
environment variables in its settings, because `.env` is not uploaded.

## Connecting Microsoft Fabric

Fabric runs in the cloud, so it needs a **public HTTPS address**. `127.0.0.1` and
`192.168.x.x` addresses will not work.

### Option A: quick test with ngrok

1. Install ngrok, create a free account, and run
   `ngrok config add-authtoken YOUR_TOKEN` once.
2. Start the API: `python Connection_API.py`
3. In a second terminal: `ngrok http 8000`
4. Check that the **Forwarding** line ends with `-> http://localhost:8000`.
   Copy the `https://....ngrok-free.dev` address.
5. Open `https://YOUR-NGROK-ADDRESS/health` in a browser to confirm it works.

Keep both terminals open while data flows. The free address can change after a restart.

### Option B: deploy to a host

See [Deploying](#deploying) and use your host's HTTPS address.

### Configure the Eventstream

1. In Fabric, open or create an **Eventstream** and add an **HTTP** source.
2. In the connection dialog:
  - **Base Url:** `https://YOUR-PUBLIC-HOST` (host only, with no path and no trailing slash)
  - **Token Audience Uri:** leave empty
  - **Data gateway:** none
  - **Authentication kind:** Anonymous (the key goes in a header instead)
3. On the source settings:
  - **Request method:** `GET`
  - **Path / relative URL:** `/api/retail/events?count=100`
  - **Headers:** `x-api-key: YOUR_API_KEY` (only if you set one). When using ngrok's free plan, also add `ngrok-skip-browser-warning: true`.
  - **JSON pointer for the data:** `/events`
4. Save, publish, and open the **Data preview** tab.

Field names in Fabric change from time to time, so yours may be worded slightly differently.

### Send the data somewhere

Add a destination to the Eventstream, either an **Eventhouse** (KQL database) or a **Lakehouse**,
and give the table a name such as `retail_events`. Example KQL queries:

```kusto
retail_events
| take 10

retail_events
| summarize orders = count() by order_status, currency
```

Amounts are in each store's own currency, so group by `currency` or convert with `fx_rate_to_usd`
before summing revenue across stores.

## Deploying

Do not use `python Connection_API.py` in production. It starts Flask's development server.
Use a production server behind HTTPS:

```bash
# Linux / macOS
gunicorn -w 2 -b 0.0.0.0:8000 Connection_API:app

# Windows
waitress-serve --port=8000 Connection_API:app
```

On a hosting service such as Azure App Service, set the start command to one of the above
(using the port the host expects), and add your settings as environment variables.

## About the generated data

Each event is one retail supply chain transaction with roughly 120 fields covering the order,
customer, product, supplier, warehouse, store, inventory, purchase order, finance, shipment,
returns, demand forecast, quality and metadata. `schema_version` is `1.1`.

How the data is kept realistic:

- **Fixed catalog:** products, suppliers and customers are created once and reused, so the same
  IDs repeat across events and joins or aggregations work. Each supplier keeps one email,
  phone number and lead time.
- **Order status drives everything else:** shipment, payment, returns and dates always agree.
  Cancelled orders have no shipment. Only delivered orders can be returned. Cancelled orders are never
  marked as paid. Delivered orders always have a delivery date.
- **Sensible dates:** order, shipment and actual delivery dates are never in the future.
  In-transit orders have an expected delivery date in the future, and delayed ones are already past it.
- **Currency:** each event uses its store's currency, with static illustrative exchange rates.
  `selling_price`, `unit_cost` and `inventory_value` are in USD.
- **Shipping:** distance comes from the warehouse and store locations, and emissions from distance,
  weight and transport mode.
- **Purchase orders:** the received quantity matches the status (for example, "Completed" means fully received).
- **Timestamps:** all events from one API call or one CLI run share the same `event_timestamp`.

Fields that are empty on purpose (`null`) when they do not apply include `shipment_id`,
`tracking_number`, `shipping_carrier`, `shipment_date`, `actual_delivery_date`, `return_id`,
`return_reason` and `temperature_celsius`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError: faker` or `flask` | The virtual environment is not active, or dependencies are not installed. Activate it and run `pip install -r requirements.txt`. |
| `RuntimeError: PORT must be an integer` | A value in `.env` is invalid. Remove stray spaces, quotes or letters. |
| `Address already in use` | Another program uses the port. Change `PORT` in `.env` or publish a different host port, for example `-p 8080:8000`. |
| Container exits immediately | Run `docker logs retail-events-api` to inspect the startup error. Check the Dockerfile command and required environment variables. |
| Cannot reach the API from the host | Confirm the container is running with `docker ps`, that the port is published with `-p 8000:8000`, and that Gunicorn binds to `0.0.0.0:8000`. |
| Browser shows 401 | `API_KEY` is set. Send the `x-api-key` header, for example with `curl`. |
| Fabric shows rows with `service`, `status`, `endpoints` | Fabric is calling `/`. Set the path to `/api/retail/events?count=100`. |
| Fabric preview is empty | Check that the API and ngrok are running, the JSON pointer is `/events`, and ngrok's Forwarding line points to the right port. |
| Fabric receives HTML instead of JSON | Add the header `ngrok-skip-browser-warning: true` when using the free ngrok plan. |
| `'ngrok' is not recognized` | ngrok is not installed or not on your PATH. Install it and open a new terminal. |
| `.env` is ignored | Make sure it is named exactly `.env` (not `.env.txt`) and sits in the same folder as `Connection_API.py`. |

## Security notes

- Never commit `.env` or share your API key. `.gitignore` already excludes `.env`.
- Always set `API_KEY` on a public address.
- Do not bake `.env` or API keys into the Docker image. Pass secrets at runtime with `--env-file` or your hosting platform's secret/environment-variable settings.
- Make sure `.env` is excluded by `.dockerignore` as well as `.gitignore`.
- If a key leaks, generate a new one and update it on the server and in Fabric.
- The data is entirely synthetic, but the API still burns compute on every request, so keep `MAX_EVENT_COUNT` reasonable.
since I created the docker file so add this as well such as creating the image and container for isolation and make my Readme file Dynamic and join the image as sample output for docker as well
