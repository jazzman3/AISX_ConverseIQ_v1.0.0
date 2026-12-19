# Operations and deployment

## Operational roles
Admin: source indexing, own conversations, approval review, aggregate reporting. Operator: own sessions, preferences, requests, feedback. Reviewer: own sessions and independent tenant approval, aggregate reporting. Viewer: read-only own sessions/preferences and tenant source catalog. No admin override of another user's chat; reviewers see scoped pending/historical action inputs and outbound preview. Tenant knowledge is shared within tenant, not per-department. Do not ingest restricted knowledge without finer ACLs.

## Local startup and validation
Use README instructions. Health endpoints /health/live and /health/ready do not authenticate and return only status. Readiness checks SQLite, not worker or provider. Confirm worker by sending a local question and checking transition queued -> running -> completed. No secrets in logs; don't log headers or request contents at ingress. Keep .env and DB out of Git. Open localhost only. Linux/Windows filesystem access restrict to deployment account. Synthetic demo sources are not company policies.

## External integration checklist
Provision a read-only dedicated identity; confirm trusted endpoint DNS/TLS and allowed network routes. Configure scoped tenant and HTTPS endpoint only. Verify LLM response contract (choices[0].message.content and optional usage prompt_tokens/completion_tokens), token cap compatibility, supported model, pricing and timeouts. Verify MCP tool name lookup_knowledge and query string schema against approved server. Test with fabricated inputs only. Require independent approval and inspect outbound preview. If model provider reports missing usage, actual cost is unknown; reservation remains. Model drafts and MCP returns are marked unverified, never indexed automatically. For changes to model/endpoint/prices, pending approvals become invalid at claim. Rotate tokens and recreate processes. External credentials should be stored in secrets manager or environment injection, never in application source.

## Failure routing
| Symptom | Action |
|---|---|
| 401 | Check token expiry, issuer/audience, RS256, trusted JWKS and claims; don't paste tokens in logs |
| 403 | Check role, tenant, same-user approval prohibition and synthetic-only policy |
| 409 | Pending turn, stale approval or reused idempotency key; inspect job before retrying |
| Queued job | Start worker, confirm same DB and settings, check permissions/disk |
| Awaiting approval | Use separate reviewer/admin identity; approval valid up to one hour |
| Failed external call | Inspect provider telemetry without secrets; no auto-retry; new turn only after checking outcome |
| Expired running job | Worker may have crashed; wait for sweep, confirm external outcome before resubmission |
| Budget failure | Check configured ceilings and UTC ledger; adjust only with approval, do not bypass |
| SQLite busy | Avoid long transactions; inspect disk, run one worker, use managed DB for scale |
| Poor answer | Inspect evidence, version, query vocabulary; submit feedback and curate sources |

## Backup, restore and maintenance
Run python deploy/backup.py data/converseiq.db data/backup-YYYYMMDD.db (unique destination). SQLite online API produces a consistent snapshot and integrity check. Encrypt backup at rest, restrict permissions and test restore in an isolated deployment. For restore, stop API/worker, preserve existing DB plus WAL/SHM as incident evidence, restore validated backup to a fresh path; configure CONVERSEIQ_DB to restored path, check integrity, run tests, restart. Never restore over live WAL files. Jobs restored with past deadlines expire on worker sweep. Review pending approvals before restarting. Protect audit history, feedback and source data. Session deletion cascades jobs/messages/feedback/approvals and deletes related traces; tickets, audit IDs and budget ledger remain. Forgetting a preference removes active memory but not already-pinned messages/context or backups. Full erasure requires retention policy and controlled backup expiry.

## Security and production gates
Use TLS reverse proxy, SSO, egress allowlist, ingress limits, external secret management. Audit records reside in ordinary SQLite, not tamper-proof. Regex redaction is limited, not compliance. No resource-level ACL beyond tenant-wide knowledge. Review privacy impact, prompt injection, tenant and user isolation, abusive usage, model data terms, cost tracking, dependency vulnerabilities, SBOM, encryption and restore procedure. Execute load, chaos, browser, accessibility, live TLS/OIDC/MCP/model and container tests. Establish incident response, escalation ownership, rollback, alerting and SLOs. For full multi-instance deployment migrate data layer and queue with explicit lease, retry and external idempotency contracts. Do not claim SOC 2/HIPAA certification.

## Evaluation and improvement
Review citation validity, evidence availability, abstention, latency, provider token reports and feedback. Build human-labeled test sets per task and tenant with expected grounded answers, safe abstention, follow-up behavior and tool success. Evaluate regressions by task completion and human judgment, not only citation IDs. Compare baseline and proposed model/prompt under identical held-out inputs. Require review and acceptance before promoting changes. No automatic retraining or model promotion in this release.
