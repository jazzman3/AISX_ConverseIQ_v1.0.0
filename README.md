# AISX ConverseIQ
**Enterprise Conversational AI & Personalized Agent Intelligence Platform**

A production-oriented, single-node reference implementation for enterprise assistants: persistent conversations, user-controlled memory, contextual retrieval, governed actions, model drafts, feedback and operational intelligence. The default local assistant is deterministic, not a general-purpose LLM. Optional external LLM and MCP access is limited to an explicitly configured tenant and independently approved synthetic conversations. No live enterprise credentials are bundled.

ConverseIQ complements WorkflowIQ, ContextIQ, TransformIQ, FinanceIQ and the AISX Enterprise AI Operating System while demonstrating specialized conversational AI capabilities. Cross-product connector contracts are proposed; no other AISX application is required or connected.

## Quick start (Python 3.12)
Open the extracted repository in VS Code. Run:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m converseiq.demo credentials
python -m converseiq.demo seed
python -m unittest discover -s tests -v
```
On macOS/Linux, activate with `source .venv/bin/activate`. Credentials command generates an owner-readable .env and prints four role tokens. Keep them private. Never commit .env.

In two separate activated terminals:
```
python -m converseiq.launch api
python -m converseiq.launch worker
```
Visit http://127.0.0.1:8000 and sign in with the operator token. Create an internal conversation. Ask "What is the remote work policy?" or "How do I reset my password?" Ask a short follow-up ("Tell me more about it"). In Personalization, save tone=concise. Ask "What do you remember?" Open a new conversation to verify that explicit memory persists. Use /ticket VPN issue to submit an approval-gated local support request; sign in separately as reviewer, approve it, then return to the operator conversation. /status ID checks your own ticket. Admin adds approved text into the knowledge library. Reviewer/admin can inspect aggregate metrics and audits. Use separate browser profiles for operator/reviewer if desired. Refresh after a job completes.

## Architecture
```mermaid
flowchart TD
 U[Conversational workspace] --> A[FastAPI + bearer identity / RBAC]
 A --> C[Session, memory and context assembly]
 C --> R[Approved versioned lexical retrieval]
 C --> S[(SQLite WAL: messages, context, jobs, approvals)]
 S --> W[Persistent worker / queue]
 W --> G{Permissions and approval}
 G --> L[Local assistant / ticket tools]
 G --> B[Budget reservation / external scope]
 B --> P[Optional LLM / fixed MCP tool]
 L --> E[Evidence and structural checks]
 P --> E
 E --> S
 S --> D[Executive analytics / feedback / audit]
```

## Capabilities
| Requirement | Implemented |
|---|---|
| Conversational AI and intelligent assistants | Local grounded conversational response; optional provider-backed draft for synthetic sessions |
| Short-/long-term memory | Last eight messages, explicit private preferences with update/delete; persisted across sessions |
| Context engineering | Pinned sources, history, short follow-up query expansion, bounded packing for model calls |
| Personalization | Preference recall; tone=concise limits local returned evidence; other preference fields are stored, not automatically enforced |
| Agentic workflows | Durable plans for local chat, ticket creation and status, model drafting, and MCP lookup; independent approvals |
| RAG / MCP | Lexical ranked evidence passages and version IDs; fixed authorized read-only MCP tool; no vector index |
| Evaluation | Nonempty/abstention/citation-ID checks, independent feedback ratings; no verified semantic accuracy by default |
| Human feedback | Per-turn rating/note, dashboard aggregates; manual improvement loop, no auto-training |
| Optimization | Local-first path avoids remote tokens, bounded history and evidence, 512 model output token cap, conservative cost reservation, recorded provider usage |
| Multi-tenant security | Owner-private sessions/memory, tenant-wide approved knowledge, RBAC, OIDC RS256, independent reviewer, audit trail, redaction heuristic |

## Execution model
Each accepted turn gets an idempotency key and pinned context. One active job per conversation, max 30 active jobs per tenant, 500 messages per session, 100 sessions/user. A separate worker claims jobs transactionally, then executes predetermined tasks. Ticket creation is atomic with result publication. External calls are not automatically retried if outcome is unknown. After a worker crash, a claimed job expires after its deadline; operators can submit a new turn after checking outcome. Cancellation does not retract a call already sent; it blocks result publication. No arbitrary tool discovery or model-generated execution. Approvals expire after one hour, then approved execution has 90 seconds. The worker is intended for single-node use.
 
## Enterprise configuration
See .env.example. Configure a trusted RS256 OIDC issuer and JWKS HTTPS URL, audience, and signed tenant_id, sub, role claims. Acquire bearer tokens from your organization's IdP externally; no built-in browser OAuth redirect. Do not expose demo mode publicly. For a synthetic integration pilot, configure CONVERSEIQ_INTEGRATION_TENANT, LLM_URL/KEY/MODEL or MCP_URL/TOKEN (all with CONVERSEIQ_ prefix). The model uses a configurable HTTPS chat-completions endpoint; the MCP gateway expects a Streamable HTTP endpoint with fixed lookup_knowledge(query). No arbitrary tool selection. The approving reviewer can inspect pinned outbound context. Credentials are deployment-level and restricted to one tenant. The classification label is supplied by the operator/admin and is not a data classifier; enforce enterprise DLP and egress controls independently.

Cost prices use integer microdollars/token. Conservative reservation uses UTF-8 byte length plus a framing margin and 512 output tokens. Daily ledger is UTC, reserves are not refunded, and known provider usage is separately recorded; over-reservation or provider overrun can occur. No guarantee of exact provider billing, latency, or hard fiscal cap outside the application. The input estimate is not tokenizer-specific.

## Docker
After creating demo credentials or configuring .env:
```
docker compose up -d --build
docker compose exec api python -m converseiq.demo seed
docker compose logs --tail=100 api worker
docker compose down
```
Localhost port 8000, persistent named volume, non-root containers, read-only root FS. Docker build not executed here. Never down -v unless deliberately deleting data.

## Repository
- converseiq/app.py: API, identity and static UI
- converseiq/engine.py: durable jobs, guardrails, evaluation and ticket tools
- converseiq/retrieval.py: lexical passage ranking, context assembly
- converseiq/provider.py: optional approved model/MCP integration
- converseiq/db.py: SQLite schema and transaction logic
- converseiq/static/: six interactive workspaces
- tests/: system and integration fixtures
- deploy/backup.py: SQLite online backup
- docs/: deployment/operations manual, architecture and test evidence

## Production acceptance
Reference implementation, not a certified or deployed enterprise product. Live provider, hosted MCP and enterprise OIDC integrations have not been exercised; mock HTTP and local protocol fixtures are included. Local browser E2E and Docker/cloud remain unverified. Before enterprise rollout: replace SQLite with managed Postgres plus governed migrations and durable queue; enforce TLS, ingress rate limits, network allowlists and DLP; implement managed keys, encryption at rest, retention/deletion across snapshots, tamper-resistant audit export, centralized monitoring, operational SLOs and load tests; add resource-level authorization and security reviews. Do not use confidential data in synthetic mode. Semantic evaluation, personalization experiments and production quality must be calibrated to actual workflows and reviewed by humans.
