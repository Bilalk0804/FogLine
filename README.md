# FogLine

Fog-aware train ETAs for North Indian winter journeys. Built for **AWS Winter Hacks**.

Traveller registers a trip → FogLine polls train status + route visibility → Strands/Bedrock agent (with rule-based fallback) advises leave time → family gets an SNS **email** when the ETA jumps by 30+ minutes (or on the first estimate).

## Stack

- Python 3.12, FastAPI + Mangum on Lambda, EventBridge poller (15 min)
- Strands Agents + Amazon Bedrock (`BEDROCK_MODEL_ID`, region **ap-south-1**)
- DynamoDB (or in-memory locally), SNS email topic
- Open-Meteo visibility, mock train status (`MOCK_SCENARIO`)
- AWS SAM (`template.yaml`), static `web/` page

**Region:** `ap-south-1` — Bedrock models including `amazon.nova-lite-v1:0` are available there (default). No region change needed.

## Quick start (local)

```bash
cd ~/fogline
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp -n .env.example .env
```

Recommended local `.env`:

```bash
USE_LOCAL_STORE=1
MOCK_SCENARIO=worsening
FOGLINE_DISABLE_BEDROCK=1   # set 0 to call real Bedrock with your IAM user
BEDROCK_MODEL_ID=amazon.nova-lite-v1:0
AWS_REGION=ap-south-1
```

Run the API:

```bash
source .venv/bin/activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open `web/index.html` (or any static server). API base URL is in `web/config.js`.

Demo flow:

1. Submit the trip form (family email is “subscribed”; without `SNS_TOPIC_ARN` this is logged only).
2. Click **Run poll now** (calls `POST /dev/poll`, local-only when `USE_LOCAL_STORE=1`).
3. Status view shows delay, per-station visibility, leave-by time, last family message.
4. With `MOCK_SCENARIO=worsening`, each poll increases delay; family notify fires on first poll and again when ETA moves by ≥30 min.

```bash
curl -s http://127.0.0.1:8000/health | jq
curl -s -X POST http://127.0.0.1:8000/dev/poll | jq
```

## Tests

```bash
source .venv/bin/activate
pytest -q
```

Agent calls are mocked / Bedrock disabled in tests via `FOGLINE_DISABLE_BEDROCK=1`.

## SAM (build / local — do not deploy from CI)

```bash
sam build
sam local invoke PollerFunction -e events/schedule.json
sam local start-api
```

When you are ready:

```bash
sam deploy --guided --region ap-south-1
```

After deploy: set `web/config.js` to the stack `HttpApiUrl`, and have the family **confirm the SNS subscription email** before alerts arrive.

## Agent tools

| Tool | Role |
|------|------|
| `get_train_status` | Live/mock delay |
| `get_visibility` | Open-Meteo along corridor |
| `notify_family` | SNS email publish |

Structured output (`AgentDecision`): `estimated_delay_min`, `leave_for_station_at`, `confidence`, `should_notify`, `message_to_family`, `message_to_traveller`.

If Bedrock fails, the poller uses the rule-based estimator and continues.

## Notifications

- **Email via SNS only** (India SMS needs DLT — skipped).
- On `POST /trips`, FogLine calls `sns:Subscribe` for the family email.
- Recipients must confirm the AWS “Subscription Confirmation” email.
- Poller notifies on first estimate or when `estimated_delay_min` shifts by **30+** vs `last_notified_eta`.

## Demo scenarios

| `MOCK_SCENARIO` | Behaviour |
|-----------------|------------|
| `on_time` | Delay 0 |
| `heavy_fog` | ~95 min delay |
| `worsening` | Delay grows with each poll |

Stations: `providers/stations.json` (NDLS, CNB, LKO, ALD/PRYJ, PNBE, ASR, corridor stops).
