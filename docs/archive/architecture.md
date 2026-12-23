# ZeroOps architecture

**Status:** proposed for the first version, 2026-12-23. Not implemented.
**Product definition and scope:** [MVP_SPEC.md](../MVP_SPEC.md)

## 1. The central idea

ZeroOps takes a service from code to running, then repairs what does not work. Building and repairing use the same path: find the need, propose module inputs, check the plan, apply and verify.

It has two parts:

- **The agent** investigates and reasons. It has no infrastructure credentials.
- **The gateway** collects evidence, enforces policy, runs Terraform, supplies verification data and records everything.

| Coding agent | ZeroOps equivalent |
|---|---|
| Reads the repository | Reads code, Terraform, logs and live resources |
| Follows conventions | Follows policy and confirmed organizational knowledge |
| Writes code | Builds from approved Terraform modules |
| Runs tests | Checks the plan, then verifies the live service |
| Asks permission | Policy: automatic, one decision or refused |

**The model proposes, code decides.** Policy judges what Terraform will actually do, not what the model says it will do.

## 2. Components

```mermaid
flowchart TB
    DEV[Developer] <--> IF[Slack or CLI]
    OPS[DevOps approver] <--> IF

    subgraph AGENT[Agent process]
        IF <--> WF[LangGraph workflow]
        WF <--> MP[Model provider]
        WF <--> CP[(Checkpoints)]
    end

    MP <--> LLM[Local model server]

    subgraph GATEWAY[Gateway process: MCP server]
        TOOLS[Tool interface] --> READ[Read adapters]
        TOOLS --> PLAN[Terraform planner]
        PLAN --> POL[Policy engine]
        POL --> EXEC[Executor]
        TOOLS <--> GDB[(Evidence, actions, decisions, audit)]
    end

    WF <-->|MCP| TOOLS

    subgraph LAB[Local lab]
        SVC[Services in Docker]
        MQ[PostgreSQL and RabbitMQ]
        GIT[Service and infrastructure repositories]
        ORG[Catalog, policy and knowledge files]
    end

    READ --> SVC
    READ --> MQ
    READ --> GIT
    READ --> ORG
    EXEC --> GIT
    EXEC --> SVC
    EXEC --> MQ
```

| Component | Owns | Must not |
|---|---|---|
| **Slack / CLI** | Verified identity, messages, decision buttons | Make policy decisions |
| **Workflow** | Investigation loop, limits, waiting, resuming, replies | Hold infrastructure credentials |
| **Model provider** | Typed output from a replaceable model | Call tools directly |
| **Gateway** | Credentials, Terraform, policy, audit | Trust text written by the model |

The agent and gateway are separate processes on one machine, connected by MCP over stdio. The local model runs natively on macOS.

### Local lab

Docker Compose runs one PostgreSQL server and one RabbitMQ server, standing in for shared cloud infrastructure. Terraform creates everything inside them and starts the service containers.

- `dev`: where services are built. Each service gets its own database, queues and users
- `shared-events`: a messaging space owned by Platform, used in case C

This reproduces a real pattern, services that depend on infrastructure defined in Terraform. It is not a cloud provider's permission or network system.

### Approved modules

| Module | Creates |
|---|---|
| `service-database` | Database, user and generated password |
| `service-queue` | Queue with approved settings |
| `queue-access` | Read or write access for one service |
| `service-runtime` | The running container, connected to the resources above |

Generated passwords pass from one module to another inside Terraform. The model never sees them.

## 3. Request flow

```mermaid
flowchart TD
    A[Receive message] --> B{Service clear?}
    B -- No --> Q[Ask one question and wait]
    Q --> B
    B -- Yes --> S{Build or repair?}
    S -- Build --> N[Find needs in the code]
    S -- Repair --> C[Investigate, within a limit]
    N --> G[Propose module inputs]
    C --> F{Cause}
    F -- Code or undetermined --> R[Explain to developer]
    F -- Infrastructure --> G
    G --> P{Policy checks the plan}
    P -- Refused --> R
    P -- Automatic --> X[Apply the exact plan]
    P -- Decision needed --> W[Ask DevOps once and wait]
    W -- Rejected or expired --> R
    W -- Approved --> X
    X --> V{Service works?}
    V -- Yes --> R
    V -- No, repairs left --> C
    V -- No, limit reached --> R
```

If a needed type has no module, ZeroOps sends DevOps one request describing the need and its evidence, and the request ends as `needs_capability`.

**Starting limits, to be tuned:** 1 build and up to 2 repairs per request, 10 read calls per investigation, 2 retries for invalid model output and 1 question to the developer. A decision gets a reminder, then a backup approver, then expires. ZeroOps does the chasing, not the developer.

**Final states:** `resolved`, `handed_to_code`, `needs_capability`, `undetermined`, `refused`, `rejected`, `expired`, `failed`. Only passed verification produces `resolved`.

## 4. Gateway tools

### Available to the model as choices

| Tool | Returns |
|---|---|
| `get_service_context` | Owner, environments, required resources and applicable policy |
| `read_service_code` | Bounded files from the service's own repository |
| `list_modules` | Approved modules, their inputs and limits |
| `get_service_status` | Running state, restarts and health |
| `get_logs` | Recent lines, bounded and redacted |
| `get_recent_changes` | Bounded code and Terraform diffs |
| `get_declared_infrastructure` | Module inputs for one service and environment |
| `find_resource_users` | Which registered services publish to or read from a named resource |
| `get_live_access` | The service's actual resources and permissions |
| `get_org_knowledge` | Confirmed rules and past decisions for this scope |

### Called only by workflow code

| Tool | Purpose |
|---|---|
| `propose_change` | Validate the inputs, create a plan and evaluate policy |
| `record_decision` | Store an approver's decision for one exact plan |
| `apply_change` | Recheck and apply a stored plan by ID |
| `get_verification` | Return live checks after the change |
| `undo_change` | Reverse this action when it is safe |
| `request_capability` | Send DevOps one request for a missing module |

Requester and approver identities come from the verified Slack event and are added by code.

Every read returns `evidence_id`, `tool`, `status`, `observed_at` and `data`. `status` is `ok`, `missing`, `forbidden`, `unavailable` or `timeout`. Only `missing` means checked and absent.

## 5. Model contract

The model understands the message, finds what the code needs, chooses the next check and explains the result.

**Needs found in the code**

```json
{
  "needs": [
    {"type": "database", "name": "report-db", "evidence_ids": ["ev-03"]},
    {"type": "queue_read", "name": "report-jobs", "evidence_ids": ["ev-04"]}
  ],
  "uncertain": ["Whether results are published to another queue"]
}
```

**Diagnosis and proposed change**

```json
{
  "cause": "infrastructure | code | undetermined",
  "confirmed": [{"claim": "...", "evidence_ids": ["ev-17"]}],
  "hypotheses": [{"claim": "...", "evidence_ids": ["ev-19"]}],
  "unknowns": ["..."],
  "proposed_change": {
    "environment": "dev",
    "service": "report-service",
    "modules": [
      {"module": "queue-access", "inputs": {"queue": "report-results", "mode": "write"}}
    ]
  },
  "explanation_for_developer": "..."
}
```

The model never writes Terraform code. It proposes values for modules that DevOps already approved, and the gateway writes them to a file.

Code rejects unknown modules and fields, needs without evidence, evidence that does not exist, and confirmed claims based on failed checks. It cannot prove that the model read the evidence correctly. Policy, verification and evaluation cover that risk.

The explanation is in plain language and does not assume Terraform knowledge.

## 6. Policy

DevOps owns a versioned policy file. The gateway evaluates it against the machine-readable Terraform plan.

```yaml
# policy.yaml (illustrative)
default: refuse
rules:
  - id: own-service-in-dev
    result: automatic
    environments: [dev]
    modules: [service-database, service-queue, queue-access, service-runtime]
    operations: [create, update]
    resources_owned_by: requester_team
    require:
      - names_start_with_service_name
      - no_wildcard_permissions
      - no_unrelated_changes
      - within_limits
    limits: {databases: 1, queues: 3, memory_mib: 512}

  - id: over-limit
    result: decision
    environments: [dev]
    modules: [service-database, service-queue, service-runtime]
    operations: [create, update]
    resources_owned_by: requester_team
    approvers: [platform-team]

  - id: shared-resource
    result: decision
    environments: [dev]
    modules: [queue-access]
    operations: [create, update]
    resources_owned_by: another_team
    approvers: [platform-team]
```

- Each resource uses the first rule whose conditions it meets. The strictest result for any resource applies to the whole plan.
- The wildcard and unrelated-change checks apply to every rule. A plan that fails them is refused, even with a decision.
- `names_start_with_service_name` is a naming convention for new resources. It is a second barrier in case D, where the misspelled name `reprot-jobs` does not match. It will not catch every typo.
- If a condition cannot be checked, the change is not automatic.
- Organizational knowledge helps explain and diagnose. It never grants permission.

## 7. Applying a change safely

```mermaid
sequenceDiagram
    participant W as Workflow
    participant G as Gateway
    participant R as Infrastructure repo
    participant T as Terraform

    W->>G: propose_change
    G->>R: Create branch with new inputs
    G->>T: Validate and create plan
    G->>G: Check policy and store plan with its hash
    G-->>W: Automatic, decision or refused
    opt Decision needed
        W->>G: record_decision
    end
    W->>G: apply_change
    G->>G: Recheck policy, decision, expiry and versions
    G->>R: Merge the exact change
    G->>T: Apply the stored plan
    W->>G: get_verification
    G-->>W: Passed, failed or unknown
```

- **Exact approval:** the plan is saved and that same plan is applied. If the code, state or policy changes first, a new plan and evaluation are required.
- **Terraform stays the source of truth.** Nothing is changed directly in the live system.
- **One change at a time** per environment, using a lock.
- **Crash recovery:** if the process stops mid-apply, the gateway compares Git, Terraform state and live resources before continuing. It never assumes that the apply failed or succeeded.
- **Undo:** allowed only for access and runtime changes made by this action, and only if nothing changed since. This is the one case where a deletion is permitted.
- **Data is never deleted automatically.** Databases and queues stay in place after a failure, and ZeroOps reports them.
- **A failed build is kept for repair.** Undo is used when a repair did not help or the limit is reached.
- **Record:** each change has a Git history entry containing the reason, evidence, plan summary and policy rule. The lab starts with a local repository. A GitHub PR is added with Slack.

**Verification:** the service is healthy, has the declared access, and processes a synthetic test message from input to stored result. A successful `terraform apply` alone does not count.

## 8. How the cases travel through the system

| Case | Deciding evidence | Proposal | Policy | End state |
|---|---|---|---|---|
| **A. Build** | Code shows a database, a queue and access to it | All four modules | Automatic | `resolved` |
| **B. Repair** | Code publishes to `report-results`; Terraform gives no access | Add write access | Automatic | `resolved` |
| **C. Shared resource** | The missing access is to `shared-events` | Add shared access | One decision | `resolved` |
| **D. Code error** | The code reads `reprot-jobs`; the producer publishes to `report-jobs` | None | Would refuse it | `handed_to_code` |
| **E. No visibility** | The live access check is `forbidden` | None | Not applicable | `undetermined` |
| **F. Missing capability** | Code needs file storage; no module exists | Request to DevOps | Not applicable | `needs_capability` |

B to E start with the same `ACCESS_REFUSED` error and lead to four different outcomes.

## 9. Security

| Threat | Control |
|---|---|
| Instructions hidden in logs or code | Treated as data; only listed checks and approved modules can be used |
| Model proposes excessive access or resources | Naming, count and size limits, no wildcards, policy on the real plan |
| Harmful Terraform code | The model cannot write any; modules and provider versions are pinned |
| A plan contains a surprise | Deletions, replacements and unrelated changes are refused |
| Secrets in Terraform state or plans | State stays in the gateway; sensitive values are removed before anything reaches the model, Slack or logs |
| Identity claimed in message text | Ignored; identity comes only from Slack |
| Requester approves their own exception | The gateway checks the approver's team and rejects the requester |
| Old approval reused | Bound to the plan hash, with expiry and single use |

**Trust boundary:** the model and all external text are untrusted. The workflow code is trusted in this version, because it passes identities and decisions to the gateway. Before other AI clients connect directly, the gateway must authenticate users and receive decisions through a channel those clients cannot control.

## 10. Failure behavior

| Failure | Result |
|---|---|
| Model is down or keeps returning invalid output | `failed`, with the evidence so far; no change |
| A read tool fails | Recorded as unknown; other checks may continue |
| Terraform cannot create a plan | No change; the error is reported |
| Apply fails partway | Live state is checked, then repaired within the limit or reported |
| Verification is unknown | Not reported as resolved |
| Agent restarts while waiting | Resumes from its checkpoint |

LangGraph restarts an interrupted node from its beginning, so waiting nodes contain no side effects and every write uses an action ID.

## 11. Technology decisions

| Decision | Reason | Cost |
|---|---|---|
| **Terraform module inputs only** | Real infrastructure work with a small, checkable surface | Cannot fix problems inside a module |
| **Policy on the plan** | Judges the real effect | Requires careful tests for each resource type |
| **Docker, PostgreSQL and RabbitMQ** | Free, fast and reproducible | Less realistic than a cloud account |
| **LangGraph** | Bounded loop, plus waits that survive a restart | Unnecessary if the flow becomes linear |
| **MCP gateway** | Clear credential boundary, and later access from coding agents | An extra process |
| **SQLite, separate files for agent and gateway** | Enough for one machine | PostgreSQL needed for several instances |
| **Local model behind an interface** | Free evaluation runs and no dependency on one provider | Quality must be proven first |

**Model:** first candidate is [Nemotron-Labs-Cascade-3-30B-A3B, MLX 4-bit](https://huggingface.co/mlx-community/Nemotron-Labs-Cascade-3-30B-A3B-MLX-4bit), then [Nemotron 3 Nano](https://huggingface.co/mlx-community/NVIDIA-Nemotron-3-Nano-30B-A3B-4bit), then a cloud model on synthetic data. It passes if, on 10 fixed prompts, every output is valid after retries, at least 8 next checks are sensible, and missing evidence is always recognized.

**Language and libraries:** Python 3.12, uv, Pydantic, LangGraph, the official MCP Python SDK and Slack Bolt in Socket Mode.

## 12. Repository layout

```text
ZeroOps/
  MVP_SPEC.md
  docs/
  src/zeroops/
    agent/        # workflow, prompts, Slack, CLI, model provider
    gateway/      # MCP tools, Terraform, policy, verification, adapters
    contracts/    # shared typed models
  lab/
    compose.yaml
    services/     # synthetic services, including the code error
    terraform/    # approved modules and the dev environment
    org/          # catalog.yaml, policy.yaml, knowledge.yaml
    scenarios/    # set up and reset cases A to F
  evals/
  tests/
```

`agent` must not import from `gateway`. They share only `contracts`, and a test enforces this.

## 13. Build order

| # | Build | Done when |
|---|---|---|
| 1 | **Lab and modules** | The service runs from the four modules by hand, and each fault in B to D reproduces |
| 2 | **Gateway, read only** | Every tool returns correct evidence, including `forbidden` and `timeout` |
| 3 | **Terraform and policy** | A and B complete by calling the gateway without a model; unsafe plans are refused |
| 4 | **Repair agent through the CLI** | The model gate passes, and B, D and E end in the right state |
| 5 | **Build agent through the CLI** | A and F work, including on a service not used during development |
| 6 | **Slack, GitHub PR and decisions** | C survives a restart while waiting, and applies once |
| 7 | **A real developer tries it** | Feedback is recorded and leads to a change |
| 8 | **Evaluation and demo** | The comparison with today's process is reproducible |

Steps 1 to 3 need no model. Repair comes before build because it needs smaller decisions from the model. The DevOps conversation from the specification runs alongside steps 1 to 3 and must finish before step 4.

## 14. Open risks

1. **DevOps may not accept automatic changes, even in dev.** A decision can be required for everything. The developer still stops being the messenger, but some waiting remains.
2. **Finding needs in code may be unreliable.** Names can come from configuration or libraries. Running the service catches some misses, but unused resources are harder to notice.
3. **Simpler tools may be enough.** A coding agent plus policy checks in CI, or a fixed template, could cover the common cases. The evaluation must test this directly.
4. **Four modules may be too narrow.** Interviews should show which types real services need.
5. **Dev may not be isolated in real companies.** Shared accounts, networks or cost can make a dev change risky.
6. **The local model may be too weak for multi-step work.** The model gate decides this before the build agent is written.
