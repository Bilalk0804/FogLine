# FogLine

Fog-aware train ETAs for North Indian winter journeys. Built for **AWS Winter Hacks**.

Traveller signs in → registers a trip → FogLine polls train status + route visibility → Strands/Bedrock agent advises leave time → family gets an SNS **email** when the ETA jumps by 30+ minutes (or on the first estimate).

## Live demo

| | URL |
|---|---|
| **Web UI (HTTPS)** | https://d2heo16pvt79h7.cloudfront.net |
| **API (`/prod`)** | https://153xzxddsg.execute-api.ap-south-1.amazonaws.com/prod |

1. Open the web UI → **Register** / **Login** (email + password).
2. Create a trip (e.g. NDLS → CNB). Family email is SNS-subscribed (confirm the AWS email once).
3. The EventBridge poller runs every 15 minutes (or wait for the next cycle). Status shows delay, leave-by time, and Bedrock guidance.

`GET /health` is public. Trip routes require `Authorization: Bearer <JWT>`.

## Architecture

```mermaid
flowchart LR
  UI[CloudFront_S3_UI] -->|HTTPS_JWT| APIGW[API_Gateway_HTTP]
  APIGW --> API[Lambda_FastAPI]
  API --> Users[(DynamoDB_users)]
  API --> Trips[(DynamoDB_trips)]
  API --> SNS[SNS_email]
  EB[EventBridge_15m] --> Poller[Lambda_poller]
  Poller --> Trips
  Poller --> Bedrock[Bedrock_Nova_Lite]
  Poller --> SNS
  Poller --> Meteo[Open_Meteo]
```

**Security**

- **In transit:** HTTPS via API Gateway + CloudFront (`redirect-to-https`).
- **Auth:** HS256 JWT (`JWT_SECRET` env / SAM `JwtSecret` — never committed).
- **At rest:** Fernet encrypts family email/phone in DynamoDB (`FERNET_KEY` / SAM `FernetKey`).

## AWS services

| Service | Role |
|---------|------|
| Lambda | FastAPI API (`fogline-api`) + poller (`fogline-poller`) |
| API Gateway HTTP API | TLS front door, stage `prod` |
| DynamoDB | `fogline-users`, `fogline-trips`, `fogline-snapshots` |
| SNS | Family email alerts (`fogline-alerts`) |
| EventBridge | 15-minute poll schedule |
| Bedrock + Strands | Nova Lite agent (`apac.amazon.nova-lite-v1:0`) |
| S3 + CloudFront | Hosted demo UI |
| SAM / CloudFormation | Stack `fogline` in **ap-south-1** |

## Stack (local)

- Python 3.12, FastAPI + Mangum, EventBridge poller
- Open-Meteo visibility, mock train status (`MOCK_SCENARIO`)
- JWT + Fernet (see `.env.example`)

## Quick start (local)

```bash
cd ~/fogline
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp -n .env.example .env
```

Generate secrets (do not commit them):

```bash
# openssl rand -hex 32  → JWT_SECRET
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # → FERNET_KEY
```

Recommended local `.env`:

```bash
USE_LOCAL_STORE=1
MOCK_SCENARIO=worsening
FOGLINE_DISABLE_BEDROCK=1
BEDROCK_MODEL_ID=apac.amazon.nova-lite-v1:0
AWS_REGION=ap-south-1
JWT_SECRET=...
FERNET_KEY=...
```

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open `web/index.html` (set `web/config.js` to `http://127.0.0.1:8000` for local).

## Tests

```bash
source .venv/bin/activate
pytest -q
```

## Deploy

```bash
sam build --region ap-south-1
sam deploy --stack-name fogline --region ap-south-1 \
  --capabilities CAPABILITY_IAM --resolve-s3 \
  --parameter-overrides \
    "BedrockModelId=apac.amazon.nova-lite-v1:0" \
    "JwtSecret=$JWT_SECRET" \
    "FernetKey=$FERNET_KEY"
```

Sync the UI after changes:

```bash
aws s3 sync web/ s3://fogline-web-854847082042/ --delete
# invalidate CloudFront distribution from stack output WebUrl
```

## Agent tools

| Tool | Role |
|------|------|
| `get_train_status` | Live/mock delay |
| `get_visibility` | Open-Meteo along corridor |
| `notify_family` | SNS email publish |

If Bedrock fails, the poller uses the rule-based estimator and continues.

## Notifications

- **Email via SNS only** (India SMS needs DLT — skipped).
- On `POST /trips`, FogLine calls `sns:Subscribe` for the family email.
- Recipients must confirm the AWS subscription email.
- Poller notifies on first estimate or when ETA shifts by **30+** vs `last_notified_eta`.

## Demo scenarios

| `MOCK_SCENARIO` | Behaviour |
|-----------------|------------|
| `on_time` | Delay 0 |
| `heavy_fog` | ~95 min delay |
| `worsening` | Delay grows with each poll |

Region: **ap-south-1**. Repo: secrets stay in `.env` / SAM parameters only — never commit real `JWT_SECRET` or `FERNET_KEY`.
