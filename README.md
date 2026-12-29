# Inventory Tracker

A full-stack web app that turns your past weekly sales into purchase recommendations. Record how many units of each item you used each week and the profit margin that week earned, and the app calculates how much of each item to buy per day, week, and month, with the most profitable weeks counting the most.

Built with a React front end, a Flask REST API, and SQLite for storage.

## How it works

Each recorded week is one row of a matrix **A** (units used per item) paired with that week's profit margin in a vector **b**.

1. Each week's weight is its margin, with negative margins treated as 0, divided by the sum of all weights. If no week has a positive margin, every week is weighted equally.
2. The recommended weekly quantity for each item is the weighted average of its units across all weeks (`Aᵀ · weights`).
3. Daily is weekly ÷ 7. Monthly is weekly × 52/12.

**Example:** two weeks of one item, 10 units at a margin of $1 and 20 units at a margin of $3. The weights are 0.25 and 0.75, so the recommendation is 10 × 0.25 + 20 × 0.75 = **17.5 units/week**.

At least 2 weeks of data are required before results can be calculated.

## Features

The interface has four tabs:

| Tab | What it does |
| --- | --- |
| **Items** | Add, edit, and delete inventory items, each with a name and unit cost |
| **Weekly Entry** | Record, edit, and delete weeks: units used per item plus that week's margin |
| **Results** | Calculate recommended daily, weekly, and monthly purchase quantities |
| **Insights** | Show each item's usage range, the range seen in above-median-margin weeks, and the Pearson correlation between usage and margin |

Insights describe past patterns for your own interpretation. They are not purchase targets.

## Tech stack

- **Front end:** React, Vite, ESLint
- **Back end:** Python, Flask, Flask-CORS, NumPy
- **Database:** SQLite via Python's built-in `sqlite3`
- **Testing:** unittest

## Project structure

```
inventorytracker/
├── backend/
│   ├── api.py              # Flask routes; one database connection per request
│   ├── calculations.py     # Margin-weighted recommendation math (pure functions)
│   ├── db.py               # SQLite connection, safety settings, migrations
│   ├── migrations/         # Schema as numbered .sql files (001_init.sql, ...)
│   ├── optimization.py     # Reads and writes items and weeks in SQLite
│   ├── validation.py       # Request body validation
│   └── tests/              # unittest suite (runs offline)
├── frontend/
│   └── src/
│       ├── App.jsx         # Tabs: Items, Weekly Entry, Results, Insights
│       ├── api.js          # All requests to the back end, with readable errors
│       ├── format.js       # Money and quantity formatting
│       └── components/     # One component per tab, plus RemoveButton
└── requirements.txt
```

## Getting started

### Prerequisites

- Python 3.10+ with SQLite 3.37 or newer (check with `python -c "import sqlite3; print(sqlite3.sqlite_version)"`)
- Node.js 20.19+ or 22.13+ (required by Vite 8 and ESLint 10)

No database server or account is needed. The data is stored in `backend/inventory.db`, which is created automatically on first run and is gitignored.

### 1. Environment variables (all optional)

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_PATH` | `backend/inventory.db` | Where the SQLite database file lives |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | Origin allowed by CORS |
| `FLASK_DEBUG` | `0` | Set to `1` for Flask debug mode |

Set them in your shell, e.g. `DATABASE_PATH=/tmp/trial.db python api.py` to try the app without touching your real data.

### 2. Run the back end

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cd backend
python api.py                    # serves http://127.0.0.1:5000
```

### 3. Run the front end

```bash
cd frontend
npm ci                           # installs the exact versions in package-lock.json
npm run dev                      # serves http://localhost:5173
```

Vite proxies `/api` requests to the Flask server on port 5000, so start the back end first.

**macOS:** AirPlay Receiver also listens on port 5000, which is why the proxy targets `127.0.0.1` rather than `localhost`. If `python api.py` says the port is already in use, turn off AirPlay Receiver in System Settings → General → AirDrop & Handoff.

## API

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/api/variables` | List items |
| POST | `/api/variables` | Add an item (`name`, `unit_cost`) |
| PUT | `/api/variables/<index>` | Update an item |
| DELETE | `/api/variables/<index>` | Remove an item |
| GET | `/api/weeks` | List recorded weeks |
| POST | `/api/weeks` | Add a week (`units`, `margin`) |
| PUT | `/api/weeks/<index>` | Update a week |
| DELETE | `/api/weeks/<index>` | Remove a week |
| GET | `/api/results` | Recommended daily, weekly, and monthly quantities per item |

Invalid input returns `400`. Out-of-range indices return `404`. Request bodies over 64 KB return `413`. Errors, including `404`, `405`, and `500`, come back as JSON with an `error` message; details of a `500` go to the server log only.

## Tests

```bash
cd backend
python -m unittest                      # all tests
python -m unittest tests.test_db -v     # one file
```

The suite has 114 tests and runs offline, on in-memory or temporary SQLite databases, so it never touches `inventory.db`. It covers input validation, the recommendation math and rounding, the schema's constraints and migrations, add/update/remove behavior for items and weeks, transactions and concurrent access, and the API end to end.

## Backups

`backend/inventory.db` is the only copy of your data. To back it up safely while the app may be running, use SQLite's backup command, not a plain file copy:

```bash
sqlite3 backend/inventory.db ".backup 'inventory-backup.db'"
```

## Limitations

- All data lives in one shared database, with no user accounts or authentication.
- Recommendations are only as good as the weeks recorded. More weeks give a steadier average.