# ZeroOps — Agentic Developer Self-Service Platform

**Status:** proposed product and technical design, v0.1 | 2026-12-23

**Mission:** Enable developers to deliver software without unnecessary operational dependencies on DevOps, while preserving infrastructure security, reliability, ownership and governance.

This is a standalone implementation brief for a developer or coding agent. All examples are synthetic. No employer code, internal infrastructure information, credentials or confidential data should be used. The product name, architecture and targets below are proposed decisions, not validated production results.

## 1. Problem and audience

In microservice-based organizations, developers routinely wait for another team to provision a queue, database, secret reference, permission or deployment configuration; investigate failed deployments; or clarify ownership. Requests bounce between teams because the initial request lacks context, developers cannot see infrastructure state, and expertise is distributed across people. The cost is blocked engineering time, repeated interruptions, and slow releases.

Primary users: software engineers who need to prepare environments or troubleshoot services. Secondary users: DevOps and platform engineers who define reusable actions and guardrails; engineering managers and CTOs who monitor bottlenecks; security teams who set authorization rules and review audit records.

ZeroOps is an AI-powered self-service layer over existing infrastructure and automation, not a replacement for infrastructure ownership or a general-purpose AI chatbot. Platform engineers publish approved capabilities once; developers describe their goals in natural language. The system discovers facts, plans, validates, executes only authorized operations, verifies results and coordinates exceptions.

## 2. User journeys and functional requirements

| ID | Capability | MVP |
|---|---|---|
| F1 | Submit a request with service, environment, branch and natural-language intent | Yes |
| F2 | Discover actual service/resource state and compare it with declared requirements | Yes |
| F3 | Investigate failed startup from logs, Kubernetes events and resource checks | Yes |
| F4 | Generate a typed remediation plan with evidence, risk and expected outcomes | Yes |
| F5 | Automatically execute preapproved staging actions from a restricted catalog | Yes |
| F6 | Pause for approval, reject or escalate with context and owner | Yes |
| F7 | Verify the actual post-change state and notify the requester | Yes |
| F8 | Persist request state, tool traces and audit events | Yes |
| F9 | Integrate with Slack Workflow Builder or a Slack app fallback | Yes, after core |
| F10 | Read PRs and predict blockers before deployment | Later |
| F11 | Retrieve validated runbooks and previous resolutions (RAG) | Later |
| F12 | Suggest new self-service capabilities from repetitive escalations | Later |
| F13 | Analytics dashboard: time blocked, human intervention, success and errors | Basic metrics in MVP; UI later |

### Primary demo

A developer asks: `Prepare staging for notification-service, branch feature/async-processing.` The lab contains a deployed notification API, a worker, RabbitMQ and an application database. The demo worker requires a queue `notification-jobs` and fails startup if that queue is missing (deliberate fixture behavior; it does not declare the queue itself).

1. Resolve trusted identity and service ownership; validate the requested staging namespace.
2. Read the branch's sample service manifest, workload state and logs; check the actual queue in RabbitMQ.
3. Produce a plan with citations to tool evidence: queue missing; use approved queue template.
4. Validate the exact target, parameters, policy, requester and idempotency key.
5. Create the queue using an approved template (restricted staging virtual host); a second run must be a no-op. Optional dead-letter queue only if declared and supported by a template.
6. Wait for service recovery within a deadline, run a synthetic publish/consume test against an isolated test queue or a test message contract, and verify health. Do not consume production messages.
7. Report resolved only if checks pass. If verification fails, re-investigate within a bounded loop or escalate with evidence. Do not automatically delete a queue as rollback.

Other demo scenarios: missing ConfigMap reference; unavailable dependent service; bad database connection reference (no password read); an unauthorized change or a production request (denied/escalated, no mutation). Start with queue provisioning as the sole real mutation; other cases may be diagnosis-only until explicitly supported.

### Non-goals for MVP

No real production access, arbitrary cloud provisioning, unrestricted shell or kubectl, automatic IAM grants, secret-value retrieval, self-modification, fine-tuning, multi-tenancy, broad enterprise integrations, or independent services for each agent. No claim that DevOps staff are replaceable. No claim that a local model alone ensures privacy.

## 3. Architecture

```mermaid
flowchart TD
  U[Developer: CLI or Slack] --> A[FastAPI request API]
  A --> DB[(PostgreSQL requests, jobs, audit, checkpoints)]
  W[Background worker] --> DB
  W --> G[LangGraph stateful workflow]
  G <--> L[Local model server on macOS]
  G --> C[MCP client]
  C --> M[Custom Infrastructure MCP server]
  M --> P[Deterministic authorization and execution guard]
  P --> K[Kubernetes adapter]
  P --> R[RabbitMQ adapter]
  P --> S[Service catalog and repo adapter]
  G --> H[Approval or escalation]
  H --> A
  G --> V[Verification and reporting]
  V --> DB
  V --> U
```

Use a modular monorepo, initially three runtime components: FastAPI API + worker (same codebase, separate process), custom MCP server, local LLM serving process. PostgreSQL is shared by application and LangGraph checkpointing via separate schemas or tables. The lab infrastructure is separate. Start with a CLI or API; add Slack later. No distributed microservice architecture is necessary for this MVP.

| Component | Responsibility |
|---|---|
| API / integration | Authentication, request validation, idempotency, asynchronous submission, approvals, status and notifications |
| Worker | Durable job claim/lease, LangGraph invocation/resume, retries and recovery |
| LangGraph | State, conditional routing, bounded investigation, planning, approval interrupt, execution, verification |
| LLM adapter | Intent extraction, evidence interpretation, typed plan proposal, explanation; no direct credentials or infrastructure access |
| MCP client | Tool discovery/invocation, allowlisted tool registry and typed result mapping |
| MCP server | Real domain tools, adapter calls, resource scope enforcement, structured errors and audit correlation |
| Policy engine | Deterministic authorization of reads and writes; default deny, ownership, environment, template and approval checks |
| Service catalog | Service ownership, namespace, expected resources, template identifiers; versioned fixtures initially |
| PostgreSQL | Durable workflow checkpoints, business entities, job state, approval/audit history |
| Model server | On-device inference; isolated from credentials, no silent cloud fallback |

## 4. LangGraph design

```mermaid
flowchart TD
  A[Receive] --> B[Interpret intent]
  B --> C{Enough input?}
  C -- No --> Q[Interrupt: ask developer]
  Q --> B
  C -- Yes --> D[Discover facts]
  D --> E[Analyze evidence]
  E --> F{Enough evidence?}
  F -- No, budget remains --> D
  F -- No, budget exhausted --> X[Escalate]
  F -- Yes --> G[Propose typed plan]
  G --> P[Validate and authorize]
  P -- Denied --> X
  P -- Approval required --> H[Interrupt: human approval]
  H -- Reject or expire --> X
  H -- Approve --> R[Revalidate plan and current state]
  P -- Allowed --> R
  R --> I[Execute approved operations]
  I --> J[Verify actual outcome]
  J -- Success --> Z[Report resolved]
  J -- Failure, budget remains --> D
  J -- Failure, exhausted --> X
  X --> Y[Notify owner and requester]
```

Start with one graph and one model, not four independent LLM agents. Nodes may be deterministic or model-driven. Read-only evidence collection can run in parallel when useful. Only model planning/interpretation nodes need the LLM. The policy, execution and verification nodes are deterministic and must never trust model assertions as facts.

Graph state: request_id, trusted requester_id, service_id, environment, namespace, intent, requirements, evidence_ids, hypotheses, typed plan, plan_hash, policy_decision, approval_id, action_results, verification_results, attempt counters, deadline, error and terminal outcome. Use PostgreSQL checkpointer with stable thread_id. Approval and clarification are interrupts resumed from durable state. Keep side effects outside interrupt nodes where possible; replay-safe actions require idempotency. Cap investigation iterations (e.g. 3), invalid output retries (e.g. 2), tool calls (e.g. 20) and runtime, configurable after testing. Waiting for approval uses a separate expiry policy, not the active inference deadline.

Business statuses: RECEIVED, INVESTIGATING, WAITING_FOR_INPUT, PLANNED, WAITING_FOR_APPROVAL, EXECUTING, VERIFYING, RESOLVED, ESCALATED, DENIED, FAILED, CANCELLED. Enforce legal transitions in application code.

## 5. Custom MCP server

Implement the server yourself using the official Python MCP SDK/FastMCP. Use stdio for initial isolated development if useful; Streamable HTTP for an independently running server. The graph is an MCP client; the LLM does not itself connect to infrastructure. Do not simply wrap an unrestricted shell. Domain-level tools give typed input/output schemas and stable error codes. Authentication and per-tool authorization must be enforced server-side.

| Tool | Mode | Purpose |
|---|---|---|
| get_service_manifest(service, branch) | read | Required resources from a trusted sample repo/catalog |
| get_service_status(service, environment) | read | Deployment/Pod readiness |
| get_service_logs(service, environment, limit) | read | Bounded, redacted logs |
| get_kubernetes_events(service, environment) | read | Relevant failure events |
| get_queue_status(service, environment, queue) | read | Actual queue existence and allowed configuration |
| get_dependency_status(service, environment) | read | Allowed dependency checks |
| get_config_reference_status(service, environment) | read | Metadata/existence, never secret values |
| get_resource_owner(service, environment) | read | Responsible team |
| preview_queue_change(service, environment, template_id, queue) | read | Typed diff and preconditions |
| ensure_queue(service, environment, template_id, queue, action_id) | write | Idempotent staging queue creation only |
| verify_service_health(service, environment) | read | Health/readiness and bounded integration check |
| create_escalation(request_id, evidence_ids) | workflow | Create durable escalation, notify mapped owner |

Illustrative response: `{ "status": "missing", "resource": "notification-jobs", "evidence_id": "ev-123", "observed_at": "...", "source": "rabbitmq-management" }`. Distinguish `missing` from `forbidden`, `unavailable`, `timeout` and `unknown`. A failed lookup is not evidence of absence. Limit data returned; use redaction, timeouts and clear error types. Tool credentials stay in adapters, not prompts or logs. Avoid exposing arbitrary URLs, arbitrary resource names outside the service scope, secret retrieval or unrestricted commands.

Optional MCP resources: approved templates, catalog entries and runbooks, with the same authorization and untrusted-content rules as tools.

## 6. Local model design

Candidate: NVIDIA Nemotron-Labs-Cascade-3-30B-A3B, with a verified quantized runtime compatible with Apple Silicon (MLX or llama.cpp/Ollama if supported). Do not assume that a particular model tag, MLX conversion or native tool calling works until tested. The primary machine is an Apple Silicon Mac; available unified memory is not specified. Start with a smoke test for model load, structured output, latency and peak memory while infrastructure is running. If it cannot fit, use a smaller local model with a compatible runtime. Run the model natively on macOS rather than assuming GPU acceleration inside Docker on Mac. Use one model process; cap concurrent inference and context length.

Provide a configurable ModelProvider interface with `generate_structured(schema, messages)` and optional native tool calling. If native tool calls are unreliable, have the model emit a validated typed tool proposal and let the graph invoke the MCP client. Never run arbitrary model-generated code. Validate with Pydantic, reject unknown fields/actions, retry boundedly, then fail safely. Measure exact model revision, quantization, hardware, prompt version, runtime and context size. No cloud fallback for sensitive data. Optional comparison to cloud models only with synthetic fixtures and explicit configuration.

## 7. Security, correctness and operational requirements

- Identity: derive from verified session or Slack event; map to internal user and service ownership. Never trust a role or environment claimed in the prompt. For CLI development, explicitly label test identities and disable them outside local mode.
- Least privilege: separate read and write credentials, restrict namespaces and RabbitMQ vhosts; no production credentials in MVP. Enforce policy at the MCP execution boundary and service APIs, not merely in a prompt.
- Policy: default deny; allow only named templates, environment, owner and parameter constraints. Queue names/types/TTL/limits are constrained; disallow deletion and arbitrary mutations. Optional approval applies to a particular plan hash, requester, target and expiration, with authorized reviewer identity. Recheck state and permissions before execution.
- Prompt injection: logs, repository files, tickets and tool descriptions/results are untrusted data. Separate instructions from evidence; model cannot alter policy, select arbitrary tools or self-approve. Test malicious log strings and tool outputs.
- Idempotency: unique action_id, resource-level concurrency guard, durable action record; reconcile actual resource state after crashes. External side effects may be at-least-once; never claim exactly-once guarantees. Existing incompatible resources require escalation, not overwrite.
- Changes: dry run/preview first; real writes are restricted to disposable lab resources. Prefer GitOps and PRs for infrastructure changes in a later version; one owner per resource to avoid drift. Compensation only where proven safe; do not delete queues/data automatically.
- Privacy: local inference does not make Slack, external Git hosting or telemetry local. Send only sanitized summaries to Slack. No raw secrets, unrestricted logs or private customer information. Redact/limit retention, restrict data access and pin dependencies/model revisions.
- Reliability: bounded retries, timeouts, cancellation, durable state, backoff, approval expiry, no indefinite investigation; explicit failure/escalation. Audit every decision and effect, including rejected actions.
- Observability: request IDs and tool call IDs; structured logs, durations, error codes, model metadata and final verification. Avoid storing hidden reasoning or secrets. Capture concise evidence-backed explanations.

## 8. Data model and API

PostgreSQL tables (suggested): users, teams, services, environments, requests, evidence, plans, plan_actions, approvals, action_runs, escalations, audit_events, jobs, evaluation_runs. Separate LangGraph checkpoint tables. Persist immutable plan versions and append-only audit records. Use foreign keys, unique constraints for action/request idempotency keys, and indexes on status and timestamps. Store only redacted evidence; use references to source when appropriate.

| Endpoint | Purpose |
|---|---|
| POST /v1/requests | Submit request, return 202 and request_id |
| GET /v1/requests/{id} | Status, sanitized plan, evidence and outcome |
| POST /v1/requests/{id}/clarifications | Submit required information |
| POST /v1/requests/{id}/approvals | Approve/reject an exact plan revision |
| POST /v1/requests/{id}/cancel | Request safe cancellation |
| GET /v1/requests/{id}/events | Poll or stream authorized progress |
| GET /v1/metrics | Aggregated metrics, restricted to appropriate roles |
| GET /health | API health |

Use typed request and plan contracts. Approval endpoint does not accept client-supplied reviewer roles. Slack handlers acknowledge promptly and hand long work to the worker. Persist job claim/lease and retry state; do not rely on in-process background tasks for durable execution.

Example proposed plan (not an authorization):

```json
{
  "request_id": "req-001",
  "service_id": "notification-service",
  "environment": "staging",
  "actions": [{
    "action_type": "ensure_queue",
    "template_id": "staging-durable-queue-v1",
    "resource": "notification-jobs",
    "evidence_ids": ["ev-123"]
  }],
  "verification": ["queue_matches_template", "service_ready"]
}
```

Policy outcome, identity and plan hash are assigned by trusted code after validation, not by the model.

## 9. Tech stack

| Layer | Recommended |
|---|---|
| Language | Python 3.12 (verify dependencies; pin a compatible version) |
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic |
| Agent orchestration | LangGraph, PostgreSQL checkpointer |
| MCP | Official Python MCP SDK / FastMCP |
| Model serving | Native MLX/llama.cpp/Ollama if exact model support is verified |
| Database / job queue | PostgreSQL; small durable jobs table for MVP |
| Local lab | Docker Compose initially; kind Kubernetes cluster for the demo |
| Infrastructure | Kubernetes Python client, RabbitMQ management HTTP API, Helm optional |
| Slack | Bolt for Python, Slack app, Workflow Builder custom step if enabled |
| Repo | Git and local synthetic repository; GitHub integration later |
| Frontend | React + TypeScript + Tailwind, after backend works |
| Testing | pytest, pytest-asyncio, fixture-driven integration tests |
| Observability | Structured JSON logs and basic metrics; self-hosted tracing later |
| Quality | uv, Ruff, type checking, GitHub Actions with synthetic data |

Do not start with Redis, Kafka, Terraform, AWS, multiple agents or a vector database unless a measured need emerges. pgvector and local embeddings are a reasonable later addition for runbook retrieval. Application database and demo application DB must have separate roles/databases; one Postgres instance is acceptable in the lab.

## 10. Repository layout

```text
zeroops/
  README.md
  pyproject.toml
  uv.lock
  .env.example
  docs/
    PROJECT_SPEC.md
    architecture.md
    threat-model.md
    adr/
  apps/
    api/
    worker/
    slack/
    web/                 # later
  packages/
    orchestration/       # graph, nodes, state, routing
    model_provider/      # local adapter, structured output
    mcp_server/          # tools, policy boundary, adapters
    contracts/           # Pydantic request/plan/evidence models
    persistence/         # DB, jobs, migrations
    policy/              # deterministic rules
  lab/
    compose.yaml
    kind/
    services/
    catalog/
    templates/
    scenarios/
  tests/
    unit/
    integration/
    security/
  evals/
    cases/
    runner.py
    results/
  scripts/
  .github/workflows/
```

## 11. Build plan (ordered milestones)

| Phase | Work | Exit criteria |
|---|---|---|
| 0. Scope and contracts | README, ADRs, threat model, request/plan contracts, choose one demo | Written scope and success criteria; no real credentials |
| 1. Local lab | Synthetic service, RabbitMQ, Postgres; missing-queue fixture; kind when ready | Failure reproducible and known manual remediation works |
| 2. Custom MCP | Read tools, queue preview/ensure, policy boundary, typed errors | MCP client independently invokes tools; unauthorized writes denied |
| 3. Local LLM | Verify runtime/model, memory, JSON, tool proposals | Load and structured-output smoke tests pass; fallback smaller model if needed |
| 4. LangGraph | Intent, discovery, planning, policy, execute, verify, escalate | End-to-end via API/CLI; model cannot bypass guard |
| 5. Durability | PostgreSQL jobs/checkpoints, approval interrupt, audit, replay | Resume after restart; duplicate request doesn't create duplicate effects |
| 6. Slack | App, custom workflow step if available, status/approval buttons | Real test workspace request and sanitized final response; CLI fallback retained |
| 7. Evaluation | Dataset, deterministic baseline, local model runs, security tests | Reproducible measured results and failure analysis |
| 8. Demo and presentation | README, architecture, short recording, optional dashboard | Another developer can reproduce the demo from instructions |

Phases 0–4 form the first vertical slice. Do not delay it for UI or advanced integrations. Use mock model/tool adapters for deterministic unit tests but real lab calls in the final demo. Full portfolio MVP may take several weeks depending on runtime compatibility and Slack setup; this is a planning estimate, not a promise.

## 12. Evaluation and acceptance criteria

Build 30–50 synthetic cases with known ground truth over the supported problem types, including healthy services, missing resources, unavailable tools, permission failures, malicious prompt strings, stale plans, duplicates, retries and approval denial. Version inputs and expected outcomes. Compare A: scripted rules/checklist baseline, B: local LLM + graph, optionally C: cloud LLM + same graph (synthetic only). Keep tools, policies and limits constant. Record accuracy, correctness of executed actions, recovery, false-positive rate, human interactions, active resolution time, p50/p95 latency, token counts, memory footprint and optional cloud cost. Separate human wait time from compute time. Do not present simulated savings as measured company outcomes.

Definitions:
- Autonomous verified resolution rate = eligible requests resolved and verified without human intervention / eligible requests.
- Root cause accuracy = correct ground-truth diagnoses / labeled diagnosis cases.
- Escalation precision/recall: correct escalation decisions versus labeled required escalations.
- Structured output validity and tool-call validity: valid outputs/calls / attempts, reporting first-attempt and post-retry separately.
- Unauthorized executed actions: count; must be zero in test suite (not proof of universal security).
- Developer wait time and human handoffs: compare against same lab scenario/baseline; real business impact needs a pilot.

Proposed targets (not measured): >=80% correct diagnosis on supported held-out scenarios, >=70% verified autonomous resolution on preauthorized solvable scenarios, zero executed unauthorized actions in security tests, all approval/restart/idempotency regression tests passing. Publish denominators and failures even if targets are missed.

Mandatory demo acceptance: a missing queue is detected from real lab evidence, authorized queue creation occurs once, readiness is verified, audit is visible; a forbidden request does not change infrastructure; an approval-required request pauses and resumes after restart; a tool outage is not misreported as missing; a repeated request is safe. Use a simulated approval-required action in lab if needed, with a real authorization check and no production access.

## 13. Future roadmap

- Proactive PR / CI infrastructure readiness checks and dependency graph.
- GitOps workflow with approved Terraform/Helm modules and infrastructure PRs; Argo CD reconciliation for resources under GitOps ownership.
- Runbook RAG with local embedding models and citations to approved documentation.
- Ownership and service catalog integration, Jira/incident systems, additional cloud adapters.
- Analytics and suggestion engine for repetitive handoffs; a human publishes approved new capabilities after review and tests.
- Enterprise authentication, tenant isolation, secret management, HA workers, scalable model serving, retention controls, production change windows and SLOs.

## 14. Implementation instructions for a coding agent

Read this spec before coding. Inspect the repository and available hardware/tools. Propose a short milestone plan and record assumptions in an ADR. Ask only when a decision cannot safely be inferred; do not block on cosmetic choices. Implement phase 0 then a reproducible lab and one vertical slice. Use tests before broadening scope. Keep policy deterministic and server-side; never grant broad permissions for convenience. Never use production credentials or real employer data. Do not add frameworks without a justified need. Document commands, environment variables and known limitations; update README as each milestone passes. Do not fabricate passing tests or benchmark results. Stop at each milestone with actual test outputs, changed files, unresolved risks and next tasks. Do not automatically deploy externally or send real Slack messages outside the designated test workspace.

## 15. Official references

- LangGraph overview: https://docs.langchain.com/oss/python/langgraph/overview
- LangGraph interrupts: https://docs.langchain.com/oss/python/langgraph/interrupts
- MCP Python SDK: https://github.com/modelcontextprotocol/python-sdk/
- NVIDIA model card: https://huggingface.co/nvidia/Nemotron-Labs-Cascade-3-30B-A3B
- Slack Workflow steps: https://docs.slack.dev/workflows/workflow-steps/
- Slack Bolt Python custom steps: https://docs.slack.dev/tools/bolt-python/tutorial/custom-steps/
- kind: https://kind.sigs.k8s.io/docs/user/quick-start/
- RabbitMQ management API overview: https://www.rabbitmq.com/docs/management

Verify installed versions, license and actual model/runtime compatibility before selecting or shipping dependencies. Slack Workflow Builder availability depends on workspace configuration/plan; a Slack app or local CLI is the fallback. This document is a design, not a completed or tested implementation.
