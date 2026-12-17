# Agent (Stage 2)

Strands Agents SDK + Amazon Bedrock (`BEDROCK_MODEL_ID`, region `ap-south-1`).

## Tools

- `get_train_status` — `providers.train_status`
- `get_visibility` — Open-Meteo along the corridor
- `notify_family` — SNS email publish

## Entry point

`agent.runner.run_trip_agent(trip, latest, history) -> (AgentDecision, source)`

`source` is `bedrock` or `fallback`. Failures never raise out of the poller.
