# Engineering decisions

## Data source and scope

The supplied `all_stocks_5yr.csv` contains many symbols and an extra `Name` field. The lab contract covers NVDA only, so ingestion will filter `Name == NVDA`, preserve the supplied OHLCV values without further adjustment, and write the required six-column snapshot. The unmodified source is retained locally for audit. The six-column snapshot is the deployable development data.

The unmodified source SHA-256 is `6aea253cd19de60b568143991aaf1fa482456565c389205658d236e595e716cf`. The full 1,259-row NVDA snapshot SHA-256 is `7d6111d0d9ec78b6b310038e1a65dd78ac76769dde5d3c96e46cdef531e17d48`. The initial 1,000-row DVC object remains in the packaged cache, and the Git history preserves its pointer.

## Service and deployment

Docker Compose is the required evaluation entry point. The public HTTP API and the autonomous replay listener will run in the application service. Local persistent volumes will hold model state and evidence. AWS deployment, if used, will run the same Compose stack in the selected Region `ap-southeast-2` after local behavior passes. Cloud resources and their cost require explicit user direction.

## Pending decisions

- Exact registered roll number for repository name and API identity.
- Instructor replay URL, session ID, and individual bearer token.
- Approved Slack destination and webhook for delivery evidence.
- Individual engineering challenge issued during the lab.

Model features, drift thresholds, retraining and promotion criteria will be recorded here when their executable implementation is verified. This avoids documenting a policy that the code does not actually enforce.
