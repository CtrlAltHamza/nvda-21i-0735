# NVDA Market Intelligence development plan

## Initial plan, 2026-12-05

1. Inspect the supplied CSV, retain the original locally, extract NVDA's six contract columns, validate them, and version initial and expanded snapshots with DVC-compatible recoverable data.
2. Build a chronological, leakage-safe supervised direction classifier. Compare it with a past-only frequency baseline, record genuine MLflow runs, and persist a versioned artifact with a promotion gate.
3. Build the offline and replay service around the instructor's exact HTTP contracts. Persist received snapshots, decisions, submission payloads, attempts, and receipts before any network send. Test against a local mock.
4. Add Compose persistence, automated tests, CI and GHCR publishing. Verify a clean build and startup with the documented commands.
5. Expose required metrics and endpoints. Configure Prometheus, Grafana, and Alertmanager. Demonstrate a Slack alert once the approved webhook is available.
6. Document model policy, deployment, limitations, evidence, AI interactions, and the individual challenge. Push each verified milestone.

The instructor's replay URL, session ID, and bearer token are expected later. Development uses offline data and a local mock. Slack delivery was verified with a user-provided webhook, and the offline API is deployed on AWS after local verification.

## Progress

- [x] Read the instructor specification and inspect the supplied CSV schema.
- [x] Extract and validate the first 1,000 NVDA sessions; package its DVC object.
- [x] Expand to all 1,259 NVDA sessions and package the second DVC object.
- [x] Train two chronological model candidates, retain MLflow artifacts, reject v1, promote v2, and verify leakage and fallback tests.
- [x] Implement and test autonomous replay, prediction persistence, data-quality abstention, and drift response.
- [x] Verify Compose startup, published API endpoints, container tests, and CI build.
- [x] Verify versioned GHCR publication in workflow run 47492072870.
- [x] Verify Prometheus scraping, alert rules, and the provisioned Grafana dashboard.
- [x] Trigger an API-down alert and verify one accepted Slack notification with zero failures.
- [x] Exercise drift-triggered retraining and its quality gate with a shifted-volume mock replay; pass all 23 container tests.
- [x] Save redacted Alertmanager-to-Slack delivery evidence without the webhook URL.
- [x] Add required submission metadata, AI interaction evidence, architecture, and honest challenge status.
- [x] Deploy the offline API on EC2 in `ap-southeast-2` and verify public health, readiness, model version, and API documentation.
- [x] Stop the EC2 instance after the user confirmed the public pages in their browser.
- [x] Reconcile repaired snapshot outcomes and align retraining evidence with the actual label observation cutoff; verify data-quality cases and 26 container tests.
- [x] Add a guarded one-time connection dialog for the later instructor replay, with remote-session verification and restart persistence.
- [x] Deploy the connection dialog behind a CloudFront HTTPS URL; verify hosted health, readiness, form, and setup-key rejection.
- [x] Add a distinct operations dashboard at the API root with real agent, model, quality, drift, retraining, and prediction values.
- [ ] Encrypt the CloudFront-to-EC2 origin connection before entering real instructor tokens.
- [ ] Complete challenge evidence and final submission metadata.
