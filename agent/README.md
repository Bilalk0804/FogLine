# Agent (Stage 2)

Wire a Strands agent with an Amazon Bedrock model and tools:

1. `get_train_status` — wrap `providers.train_status`
2. `get_visibility` — wrap `providers.visibility`
3. `notify_family` — publish to SNS when ETA changes meaningfully

The poller will call the agent after each snapshot (see TODO in `poller/handler.py`).
