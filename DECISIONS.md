# Engineering decisions

## Data source and scope

The supplied `all_stocks_5yr.csv` contains many symbols and an extra `Name` field. The lab contract covers NVDA only, so ingestion will filter `Name == NVDA`, preserve the supplied OHLCV values without further adjustment, and write the required six-column snapshot. The unmodified source is retained locally for audit. The six-column snapshot is the deployable development data.

The unmodified source SHA-256 is `6aea253cd19de60b568143991aaf1fa482456565c389205658d236e595e716cf`. The full 1,259-row NVDA snapshot SHA-256 is `7d6111d0d9ec78b6b310038e1a65dd78ac76769dde5d3c96e46cdef531e17d48`. The initial 1,000-row DVC object remains in the packaged cache, and the Git history preserves its pointer.

## Service and deployment

Docker Compose is the required local evaluation entry point. The public HTTP API and the autonomous replay listener run in the application service. Local persistent volumes hold model state and evidence. The user requested AWS deployment, so the verified offline API also runs in a single EC2 container in the selected Region `ap-southeast-2`. The EC2 bootstrap builds from this public repository and retains evidence on its root volume. The local Compose stack remains the monitoring and test environment.

## Pending decisions

- The registered roll number is `21i-0735`. The required repository name is `nvda-21i-0735`.
- Instructor replay URL, session ID, and individual bearer token.
- The Slack webhook has been configured locally and its delivery counters recorded. The webhook remains outside Git.
- Individual engineering challenge issued during the lab.

## Prediction model and quality gate

At the close of each visible session, the classifier uses only that session and earlier bars. Features are prior 1/3/5/10-session close returns, intraday return, high-low range as a fraction of close, and the log-volume ratio to the preceding five sessions. A standardized logistic regression provides a probability and is CPU-friendly. Labels compare the following *observed trading session's* close against the feature session close. The final visible row has no label. A chronological 70/15/15 train/validation/test split keeps future observations out of model selection. The model is then fitted on all currently labeled examples for serving.

The fixed quality gate accepts a candidate when held-out test Brier score is no more than 0.005 above the historical UP-frequency baseline on that same test period. This tolerance allows small-sample noise while rejecting material degradation. The first 1,000-row candidate scored 0.255545 versus baseline 0.246063 and was rejected. The full 1,259-row candidate scored 0.243557 versus baseline 0.245942 and was promoted. The serving pointer is atomically replaced only after a passing gate and hash-verified artifact load. The rejected candidate remains in the MLflow and promotion evidence. This historical holdout is only a development estimate; replay outcomes remain unknown.

## Replay, drift, and recovery policy

The listener polls the instructor session endpoint at its advertised interval and processes each new OPEN event once. It archives the raw bars response before validation, persists the exact decision envelope before POST, and retains the receipt and each attempt as JSON Lines. A repeated poll or restart uses the same stored envelope, so it cannot silently change a forecast. Invalid rows cause an INVALID_DATA abstention. Fewer than 21 valid bars cause an INSUFFICIENT_DATA abstention because the feature window cannot be built. Offline mode makes no central calls.

A data-distribution alert compares the most recent 20 absolute log close returns against the preceding 60 returns. The same windows compare mean volume symmetrically. The maximum ratio above 1.6 is actionable. At least 81 valid bars are required for this check. A performance alert requires at least 10 matured forecast outcomes and fires when their mean Brier loss exceeds 0.35. These thresholds are fixed in source. Data validation failures are logged separately and do not constitute statistical drift.

Each newly actionable alert queues retraining without blocking the event submission. At least 120 valid rows are required. If fewer are available, a blocked attempt is recorded and retraining remains pending for a later valid snapshot. The candidate uses the currently visible snapshot, excludes the last unlabeled feature row from fitting, records an MLflow run, and passes through the same fixed Brier quality gate. The evidence records the final visible bar as the label cutoff because its close supplies the final training label. Promotion atomically changes the serving manifest after a verified artifact load. A rejected candidate leaves the incumbent model serving. All trigger, training, gate, promotion, rejection, and submission actions are stored locally and queued for central operational evidence. A shifted-volume mock replay exercised this path in the container test suite.

The first container test exposed a packaged-data path mismatch. The image initially copied the NVDA file to `/data/nvda.csv`, while the project tests read `data/nvda.csv` from `/app`. The image, Compose configuration, and train command now use `/app/data/nvda.csv`. The full suite passed inside the rebuilt image.

The first GHCR publication passed tests and image build but received a registry `denied` response on push. The image now carries its GitHub repository as the OCI source label, which GitHub uses to connect container packages to repository workflow permissions.
