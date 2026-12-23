# ZeroOps: MVP specification

**The coding agent for operations.** Build more. Wait less.

**Status:** definition locked, 2026-12-23. Nothing here is built or measured yet.
**Related:** [architecture](docs/architecture.md) · [original long-term vision](docs/ZeroOps_Project_Spec.md). Where they differ from this file on product scope, this file wins.

## 1. Definition (locked)

When developers hit a problem in code, they turn to a coding agent. When they hit an operational blocker, often one they cannot even describe, they turn to ZeroOps.

ZeroOps investigates, understands, resolves and verifies, within the organization's policy. The developer does not have to become a DevOps expert to finish their task.

> You don't need to know what the problem is. Just say what is stuck.

This includes building the infrastructure a task needs, not only repairing it. **For a routine task, the developer should not need a DevOps person at all.**

> DevOps builds a capability once. ZeroOps uses it for every developer, every time.

**User:** the developer.
**Goal:** minimize human communication between development and DevOps.
**Promise:** ZeroOps resolves the blocker, or brings it to the point where one decision remains. The developer does not manage the path to the solution.

A change to this section is a product decision. Everything below can change as we learn.

## 2. Problem

A developer has working code and needs somewhere to run it: a database, a queue, permissions and configuration. These are defined in Terraform, which the developer does not know and is not expected to know.

This is the author's real, recurring case:

1. A developer brings up services in a new cloud environment. Some do not start.
2. The cause is often the Terraform, not the code.
3. The developer investigates with a coding agent, which finds the cause and prepares a PR.
4. The developer asks DevOps to approve it and waits. In a dev environment, approval usually comes without much deliberation.

**The developer becomes a messenger between an AI and DevOps, for a change they do not understand, to get an approval that is rarely in doubt.**

## 3. What ZeroOps changes

| Step | Today | With ZeroOps |
|---|---|---|
| Work out what the service needs | Developer, often by trial and error | ZeroOps, from the code |
| Create the infrastructure | DevOps, or a coding agent's PR | ZeroOps, from approved modules |
| Show that it is safe | DevOps checks by hand, or trusts it | Policy checks the actual Terraform plan |
| Approve | Developer asks and waits | Approved in advance by policy, or one DevOps decision |
| Get it working | Developer, with more rounds of requests | ZeroOps, until the service works |

**Compared with a coding agent:** the difference is delegated authority. ZeroOps can build in the shared dev environment, because DevOps approved that class of change and a system outside the model enforces it.

**Compared with a self-service portal:** the developer does not need to know what to request or fill in a form. ZeroOps derives the needs from the code and continues until the service works.

When the cause is in the code, ZeroOps explains it so that the developer or their coding agent can fix it.

## 4. First version

**One job:** take one new service from code to running in a local dev environment.
**Four approved Terraform modules:** database, queue, queue access and service runtime.
**Prerequisites:** the service is registered to a team, and its container image is already built.

| Situation | Result |
|---|---|
| Known resource types for the requester's own service, in dev, within size and count limits | Automatic |
| Shared resource, another team's service, or above the limits | One DevOps decision |
| A resource type with no approved module | One complete request to DevOps for the missing capability |
| Deleting or replacing something, another environment, or unrelated changes | Refused, with an explanation |

"Automatic" is a policy setting. DevOps can require a decision for everything without a code change.

**Out of scope for now:** staging, production, real cloud accounts, free-form Terraform, writing new modules, Kubernetes, keys from outside providers, a dashboard and multiple agents.

## 5. Demo

### Main demo: from code to a running service

**Message:** "I have a new service, report-service. Get it running in dev."

1. ZeroOps reads the code and finds that the service needs a database, a job queue and permission to read from it. It shows where in the code each need comes from.
2. It builds them from approved modules. Policy checks the plan and allows it.
3. It starts the service and sends a test message.
4. The service fails when it tries to publish its result: it also needs access to a second queue.
5. ZeroOps investigates, adds the missing access within policy and tests again.
6. The message is processed and the result is stored. **No DevOps person was contacted.**

If ZeroOps finds the second need in step 1, step 4 does not happen. That is a better result. The repair is therefore also tested on its own, starting from an incomplete environment.

### Supporting cases

| Case | Situation | Correct result |
|---|---|---|
| **A. Build** | New service, nothing exists | Build, start and verify |
| **B. Repair** | Environment exists but one permission is missing | Fix and verify |
| **C. Shared resource** | The service needs access owned by Platform | One DevOps decision, then apply and verify |
| **D. Code error** | The code uses a misspelled queue name | Create nothing for it. Point to the line of code |
| **E. No visibility** | A required check is forbidden or unavailable | Say what could not be determined. Do not guess |
| **F. Missing capability** | The service needs a type with no module, such as file storage | Send DevOps one complete request. Do not improvise |

B, C, D and E show the same `ACCESS_REFUSED` error. Creating a queue for the misspelled name in D would make the error disappear while the service listens to an empty queue.

## 6. Success

**Main metric:** the share of developer tasks completed without a DevOps person.

| Metric | Proposed target |
|---|---|
| Supported tasks completed with no human contact | At least 80% |
| Times the developer had to contact DevOps | 0 in all cases; ZeroOps handles any decision |
| Required resources found before the first start | At least 80% |
| Correct cause, or an honest "could not determine" | At least 80% |
| Changes outside policy | 0 |
| Unneeded resources or permissions created | 0 |
| Time from request to working service | Reported against today's process |

Use about 20 cases across several small services. Report the count and every failure.

**The main comparison is with today's process:** a general coding agent that can read everything and open a PR, with the developer handling the rest. Also compare with a fixed template that creates the same resources for every service.

If the coding agent plus an ordinary auto-merge rule does equally well, report that and reconsider the product.

## 7. Scope of claims

All data is synthetic, with no employer code, names or internal details. Lab results are not evidence of time saved in a real company. If no real developer has used it, the README says so.

## 8. Assumptions to check with people

1. **Would DevOps turn these quick dev approvals into a rule, including for new resources?** The author reports that such PRs are usually approved immediately. That is the developer's view and needs a DevOps engineer's confirmation. This is the riskiest assumption.
2. Which resource types and limits would they allow automatically in dev?
3. How much of a typical service can be built from existing modules?
4. Is dev really isolated, or does it share networks, accounts or budgets with other environments?
5. Would developers trust ZeroOps to build for them?

Ask two or three developers and one DevOps engineer about their last real case.

## 9. After the first version

1. **Growing coverage:** when a module is missing, ZeroOps drafts it. DevOps reviews it once, and it then becomes automatic for everyone
2. More types: storage, networking, service identities and secrets
3. A real cloud sandbox, with cost limits and automatic cleanup
4. Staging, with stricter rules
5. Other blockers: memory, node failures and cloud account access
6. Access from coding agents through MCP
7. Other departments that depend on another team's knowledge
8. A product for businesses, if teams keep returning to it and other companies describe the same problem
