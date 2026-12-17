# FogLine

Fog-aware train ETAs for North Indian winter journeys. Built for **AWS Winter Hacks** (Stage 1 scaffold).

Traveller registers a trip → FogLine polls live train status + route visibility → stores snapshots with per-station visibility and `estimated_delay_min` → (Stage 2) agent advises leave time and notifies family.

## Stack

- Python 3.12, FastAPI + Mangum on Lambda, EventBridge poller
- DynamoDB (or in-memory locally), SNS topic (wired for Stage 2)
- Open-Meteo visibility, mock train status (`MOCK_SCENARIO`)
- AWS SAM (`template.yaml`), static `web/` page

Region: **ap-south-1**

## Quick start (local)

```bash
cd ~/fogline
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# edit .env if needed — defaults use in-memory store + mock train
```

Run the API:

```bash
source .venv/bin/activate
export USE_LOCAL_STORE=1
export MOCK_SCENARIO=worsening   # on_time | heavy_fog | worsening
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Try it:

```bash
curl -s http://127.0.0.1:8000/health | jq

curl -s -X POST http://127.0.0.1:8000/trips \
  -H 'content-type: application/json' \
  -d '{
    "train_number": "12301",
    "journey_date": "2026-12-20",
    "boarding_station": "NDLS",
    "destination_station": "PNBE",
    "family_contact": {"name": "Amina", "email": "amina@example.com"}
  }' | jq
```

Run one poller cycle against the **same** uvicorn process (recommended for demos):

```bash
# after POST /trips ...
curl -s -X POST http://127.0.0.1:8000/dev/poll | jq
curl -s http://127.0.0.1:8000/trips/<trip_id> | jq
# call /dev/poll again with MOCK_SCENARIO=worsening to watch delay climb
```

`/dev/poll` is only enabled when `USE_LOCAL_STORE=1`.

Open `web/index.html` in a browser (or any static server). It posts to `http://127.0.0.1:8000` by default.

## Tests

```bash
source .venv/bin/activate
pytest -q
```

## SAM (build / local invoke — no deploy from CI agent)

Do **not** run `sam deploy` until you are ready (costs + permissions).

```bash
sam build

# Invoke poller once with a sample EventBridge event
sam local invoke PollerFunction -e events/schedule.json

# Local API (needs Docker)
sam local start-api
```

Guided deploy when you choose:

```bash
sam deploy --guided --region ap-south-1
```

## Demo scenarios

| `MOCK_SCENARIO` | Behaviour |
|-----------------|------------|
| `on_time` | Delay 0 |
| `heavy_fog` | ~95 min delay |
| `worsening` | Delay grows with each poll (`poll_index`) for video demos |

Stations with coordinates live in `providers/stations.json` (NDLS, CNB, LKO, ALD/PRYJ, PNBE, ASR, and corridor stops).

## Stage 2 (next)

- Strands Agents SDK + Bedrock model
- Tools: `get_train_status`, `get_visibility`, `notify_family`
- Poller agent hook (TODO in `poller/handler.py`)
- Meaningful ETA-change → SNS SMS/email
- Richer leave-for-station UX in `web/`
- Confirm Bedrock model availability in `ap-south-1` (switch region only if needed)
