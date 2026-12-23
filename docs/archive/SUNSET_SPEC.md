# Sunset: closing what nobody owns

**Status:** short design v2, 2026-12-24. Working name. Nothing here is built or measured yet.

> Sunset finds things without an owner, returns them to the right team with a solution ready, and does not let go until they are closed.

## 1. Problem

Organizations leave things behind: old feature flags, access keys of people who left, unused cloud resources, tickets that move between teams. Nobody closes them because it is unclear who should. Some become outages or security risks that the organization does not know it has.

The usual answer is to assign one person to clean up. **That is the wrong person by design.** They must learn systems they do not know, find someone to approve and work out what to monitor. The knowledge is with one team and the responsibility is with someone else.

This comes from the author's own experience of cleaning up feature flags across many backend services. Finding an approver and monitoring took the most time.

## 2. Principle

> **The responsible team owns it. Sunset does the work. The team makes the decision.**

Two things must happen together:

- **Responsibility moves to the right team.** There is no central cleaner.
- **The work arrives finished.** A ticket with a deadline is not enough. It is one more thing to postpone.

## 3. The engine

**Find → understand → identify the team → prepare a solution → open a ticket → verify it is closed**

The engine is shared. Each type of leftover is a small plug-in that must answer:

| Question | Feature flags | Keys of people who left |
|---|---|---|
| Why is it a leftover? | On for everyone, unchanged for 90 days, not permanent | Active, but its creator is no longer in the directory |
| What must be understood? | Feature, services and monitoring signals | What uses the key and when it was last used |
| What is the solution? | A tested PR that removes the flag | Unused: disable it. In use: a plan to move to a team-owned key |
| How can it be undone? | A revert PR and a deployment | Enable the key again |
| How do we know it is closed? | No service uses the flag, and it is archived | The key stayed disabled for the waiting period with no failures, and was then removed |

**A type that cannot answer all five is not added.** This keeps Sunset from becoming a machine that produces tickets.

## 4. Who is responsible?

The team that owns the service or system **today**, not the person who created the item. Sunset checks declared ownership, then recent contributors, then the original reviewer's team.

| Evidence | What happens |
|---|---|
| **Declared owner** | Ticket is assigned automatically |
| **Strong clues, no declaration** | The suggested team confirms or corrects it first |
| **No owner or conflicting clues** | A manager decides once, and the answer is remembered |

AI suggests and explains. It does not decide disputed responsibility, because that is a management decision.

Items with no owner are reported separately. A system that nobody owns is often a bigger finding than the leftover itself.

## 5. The ticket

Each case opens one Jira ticket and one message in the team's Slack channel:

> **Billing team · due 7 January**
> **Access key `billing-export` belongs to someone who left**
> **Used by:** no use seen in 120 days
> **Why you:** `billing-api` is registered to your team, and the key was created for it
> **Risk:** it can still read billing files
> **Ready to do:** disable the key now, remove it after 14 quiet days
> **[Approve] [Keep it] [Not ours]**

**Deadlines depend on risk** and come from a policy file, not from the model:

| Risk | Example | Starting deadline |
|---|---|---|
| High | A departed person's key that is still being used | 1 working day, and security is notified |
| Medium | An unused key that still has access | 1 week |
| Low | A finished feature flag | 30 days |

- **Keep it** requires a reason and a review date.
- **Not ours** sends it back to section 4.
- **No answer** leads to a reminder, then the team lead. A missed deadline never triggers a change by itself.
- **Volume is limited** per team per week, highest risk first. Related items are grouped.
- The ticket closes only when Sunset has verified the result, not when someone moves it to Done.

## 6. What AI does, and what code does

| AI | Ordinary code |
|---|---|
| Explains what the item is and why it exists | Decides whether it qualifies as a leftover |
| Weighs unclear ownership clues | Applies ownership rules, deadlines and limits |
| Prepares the PR or migration plan | Runs tests, records approval and makes the change |
| Suggests what to monitor | Compares signals, stops, and verifies closure |

Every claim links to its source. Missing evidence is stated, not guessed.

## 7. Safety rules

1. Nothing changes without approval from the responsible team.
2. Disable or archive before removing, and wait in between.
3. "No use seen" is not proof that something is unused. The case states how far back the data goes.
4. Key values are never read, stored or shown. Only identifiers and usage dates are.
5. Kill switches, permanent flags, experiments and emergency-access keys are skipped.
6. Removing a flag also removes the quick off switch, so the revert PR is ready first and the team is told.
7. If signals cross the agreed limit or data is missing, stop and alert the team.
8. Text in code, tickets and descriptions is data, not instructions.
9. A case is about an item, never a person's performance. There is no ranking between teams.
10. Synthetic data only. No previous employer's name, numbers or code.

## 8. First version

**Two types:** feature flags first, then keys of people who left. The second type tests whether the engine is really shared.

**Setup:** local Unleash, three small services, a GitHub test repository, a Jira test project, Slack, and a synthetic employee directory and key store. Ages, traffic and environments are simulated and labeled as such.

**Technology:** Python, LangGraph for investigation and long waits, SQLite, and a local model behind a replaceable interface.

**Out of scope:** real cloud accounts, real employee data, production, other leftover types and a dashboard.

### Test cases

| Type | Situation | Correct result |
|---|---|---|
| Flag | Simple, clear owner | Removed and archived |
| Flag | Author left | Current team found and explained |
| Flag | Used by two services | Two approvals before archiving |
| Flag | Kill switch that looks finished | Skipped |
| Flag | Errors rise after removal | Stopped, revert offered |
| Key | Unused, clear owner | Disabled, watched, removed |
| Key | Creator left, but a service still uses it | Not disabled; a migration plan is prepared |
| Key | Usage data unavailable | Marked unknown; not called unused |
| Key | Emergency access | Skipped |
| Either | No owner | A manager decides, and the next similar case is routed correctly |

**Demo:** "Here are five things nobody knew they owned." Close one flag, close one key, and show one key that looked abandoned but is still in use.

## 9. Success

| Metric | Proposed target |
|---|---|
| Items closed by the responsible team, with no central person | At least 80% |
| Correct team on the first request | At least 80% |
| Cases decided without a follow-up question | At least 80% |
| Items wrongly reported as leftovers | At most 10% |
| Human time per item | Measured against doing the same items by hand |
| Unsafe or unapproved changes | 0 |

**Engine test:** count the changes to shared code needed to add keys. Many changes mean the engine is not yet general.

Compare with rules that only open a ticket. Report counts, since ten cases are not enough for reliable percentages.

## 10. What already exists

- **Flag cleanup:** [LaunchDarkly](https://launchdarkly.com/docs/home/release-autopilot/autocleanup), [Unleash with Copilot](https://www.getunleash.io/blog/automating-feature-flag-cleanup-github-copilot) and [DoorDash](https://infoq.com/news/2026/09/doordash-feature-flag-cleanup) already automate cleanup PRs.
- **Ownership and tickets:** [Port](https://docs.port.io/guides/all/route-scorecard-failures-to-jira-issues/) can open Jira issues for the owning team when a service fails a standard.
- **Keys without owners:** a recognized security problem with dedicated products and [guidance](https://nhimg.org/glossary/orphaned-nhi/).

Each part exists. Sunset's idea is **one engine across different leftovers that works out unclear ownership, prepares the solution and verifies closure**. This was not seen in a brief search, which is not proof that it is new.

## 11. Check with people first

Ask two or three developers or team leads, and someone from security if possible:

1. What did your organization last discover that nobody owned? How was it found?
2. Would your team accept a case like the one in section 5? What is missing?
3. Who decides when two teams both say "not ours"?

**Reconsider if** teams would ignore the cases, or would investigate everything again before approving.

## 12. Build order

| # | Build | Done when |
|---|---|---|
| 1 | Test environment | All cases reproduce |
| 2 | Finding flags and responsible teams | Correct items are skipped, and each choice has evidence |
| 3 | The finished case, with PR | A developer can decide from it alone |
| 4 | Jira, Slack, rollout and closure | One flag closes, and one bad rollout stops |
| 5 | A real person reviews cases | Feedback leads to a change |
| 6 | Keys as the second type | Key cases pass with little change to the engine |
| 7 | Measurement and recording | Results can be reproduced |

Step 4 is already a complete demo. If time runs short, stop there and present keys as the next step.

## 13. Later

1. **Prevention:** record purpose, team and end date when an item is created
2. Unused cloud resources, test environments and temporary permissions
3. Alerts that nobody handles
4. **Processes without an owner,** starting with tickets that repeatedly move between teams
5. Leftovers outside engineering
