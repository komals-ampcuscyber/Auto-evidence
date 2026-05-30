# GRACE — Compliance Evidence Automation Platform

GRACE collects compliance evidence automatically from cloud and SaaS providers using direct APIs. Each provider has a dedicated read-only connector that fetches evidence, stores raw payloads, normalizes them, maps to compliance controls, and updates the assessment dashboard.

## Architecture

```
GRACE Frontend
    ↓
Integration Setup Page
    ↓
GRACE Backend API (FastAPI)
    ↓
Integration Service
    ↓
Secret Manager
    ↓
Scheduler / Job Queue (Celery + Redis)
    ↓
Orchestrator
    ↓
Provider Connector (AWS | Azure | GCP | GitHub | Google Workspace | Jira)
    ↓
Provider API
    ↓
Raw Evidence Store (PostgreSQL)
    ↓
Normalization Engine
    ↓
Control Mapping Engine
    ↓
Control Assessment Engine
    ↓
Dashboard / Reports
```

## Supported Providers

| Provider | Connector | Evidence Types |
|----------|-----------|----------------|
| AWS | `AWSConnector` | IAM users/roles, S3 buckets, CloudTrail, Config rules |
| Azure | `AzureConnector` | Resource groups, resources, subscriptions |
| GCP | `GCPConnector` | Asset inventory, IAM policies |
| GitHub | `GitHubConnector` | Repos, branch protection, org settings, audit logs |
| Google Workspace | `GoogleWorkspaceConnector` | Admin audit, Drive sharing, groups |
| Jira | `JiraConnector` | Projects, change issues, workflows |

All connectors use **read-only** credentials and scopes only.

## Quick Start

### With Docker Compose

```bash
docker compose up --build
```

- Frontend: http://localhost:5173
- API docs: http://localhost:8000/docs
- API: http://localhost:8000/api/v1

### Local Development

**Backend:**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
copy .env.example .env

# Start PostgreSQL and Redis (or use docker compose up postgres redis)
uvicorn app.main:app --reload --port 8000

# In separate terminals:
celery -A app.jobs.tasks.celery_app worker --loglevel=info
celery -A app.jobs.tasks.celery_app beat --loglevel=info
```

**Frontend:**

```bash
cd frontend
npm install
npm run dev
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/providers` | List supported providers |
| GET | `/api/v1/integrations?tenant_id=` | List tenant integrations |
| POST | `/api/v1/integrations` | Create integration (stores creds in Secret Manager) |
| POST | `/api/v1/integrations/{id}/test` | Test connection |
| POST | `/api/v1/evidence/fetch` | Trigger evidence collection job |
| GET | `/api/v1/dashboard/{tenant_id}` | Control assessment dashboard |

## Workflow

1. **Setup** — User configures a provider integration on the Integration Setup page with read-only credentials.
2. **Authenticate** — Integration Service stores credentials in Secret Manager and validates via the provider connector.
3. **Schedule** — Celery Beat queues periodic fetch jobs (default: every 24 hours).
4. **Collect** — Orchestrator invokes the provider connector to fetch raw evidence via direct APIs.
5. **Store** — Raw evidence is persisted in PostgreSQL.
6. **Normalize** — Evidence is transformed into a canonical schema (e.g., `identity.user`, `logging.audit_trail`).
7. **Map** — Normalized evidence is linked to compliance controls (SOC2 CC6.x, CC7.x, CC8.x).
8. **Assess** — Control Assessment Engine evaluates pass/fail/partial status.
9. **Report** — Dashboard displays control status and evidence counts.

## Project Structure

```
backend/
  app/
    api/              # REST API routes
    connectors/       # Provider-specific evidence agents
      aws/
      azure/
      gcp/
      github/
      google_workspace/
      jira/
    db/               # SQLAlchemy models
    jobs/             # Celery tasks and scheduler
    orchestrator/     # Evidence fetch orchestration
    pipeline/         # Normalization, mapping, assessment
    services/         # Integration service, secret manager
    schemas/          # Pydantic request/response models
frontend/
  src/
    pages/            # Integration Setup, Dashboard
    api/              # API client
```

## Security Notes

- Credentials are encrypted at rest via Secret Manager (local Fernet encryption for dev; swap to AWS Secrets Manager / Azure Key Vault / GCP Secret Manager in production).
- Connectors require read-only IAM roles, scopes, or tokens — never write permissions.
- MCP is **not** used for evidence collection; all data flows through direct provider APIs.

## Next Steps

- Add AWS/Azure/GCP native Secret Manager backends
- Expand control mapping rules for ISO 27001, HIPAA, PCI-DSS
- Add webhook-triggered incremental sync
- Implement evidence retention policies and audit trail
- Add MCP layer for AI assistant interaction (separate from evidence pipeline)
