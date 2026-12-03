# Inventory Tracker

A full-stack web app that turns your past weekly sales into purchase recommendations. Record how many units of each item you used each week and the profit margin that week earned, and the app calculates how much of each item to buy per day, week, and month, with the most profitable weeks counting the most.

Built with a React front end, a Flask REST API, and MongoDB Atlas for storage.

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
| **Variables** | Add, edit, and delete inventory items, each with a name and unit cost |
| **Weekly Entry** | Record, edit, and delete weeks: units used per item plus that week's margin |
| **Results** | Calculate recommended daily, weekly, and monthly purchase quantities |
| **Insights** | Show each item's usage range, the range seen in above-median-margin weeks, and the Pearson correlation between usage and margin |

Insights describe past patterns for your own interpretation. They are not purchase targets.

## Tech stack

- **Front end:** React, Vite, ESLint
- **Back end:** Python, Flask, Flask-CORS, NumPy
- **Database:** MongoDB Atlas via PyMongo
- **Testing:** unittest

## Project structure

```
inventorytracker/
├── backend/
│   ├── api.py              # Flask routes and request validation
│   ├── optimization.py     # Data model and margin-weighted calculation
│   ├── store.py            # MongoDB Atlas load/save (upserts)
│   └── test_inventory.py   # unittest suite
├── frontend/
│   └── src/                # React app (tabs, components, Insights)
└── requirements.txt
```

## Getting started

### Prerequisites

- Python 3.10+
- Node.js 18+
- A MongoDB Atlas cluster and its connection string

### 1. Configure environment variables

Create a `.env` file in `backend/` (it is gitignored):

```
MONGODB_URI=your-mongodb-atlas-connection-string
```

Optional:

| Variable | Default | Purpose |
| --- | --- | --- |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | Origin allowed by CORS |
| `FLASK_DEBUG` | `0` | Set to `1` for Flask debug mode |

### 2. Run the back end

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cd backend
python api.py                    # serves http://localhost:5000
```

### 3. Run the front end

```bash
cd frontend
npm install
npm run dev                      # serves http://localhost:5173
```

Vite proxies `/api` requests to the Flask server on port 5000, so start the back end first.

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

Invalid input returns `400`. Out-of-range indices return `404`.

## Tests

```bash
cd backend
python -m unittest test_inventory.py -v
```

The suite has 20 tests covering input validation, add/update/remove behavior for items and weeks, the margin-weighted calculation, and save/load round-trips. The tests use the database from `MONGODB_URI`. They create temporary documents with IDs starting with `_unit_test` and delete them when finished.

## Limitations

- All data lives in one shared document, with no user accounts or authentication.
- Recommendations are only as good as the weeks recorded. More weeks give a steadier average.
