# Lore: what is true today, who can explain it, and what lives in one person's head

**Status:** the original design, 2026-12-24. It describes the goal, and some of it was built differently or not at all. See the [README](../README.md) for what is built, [decisions](decisions.md) for what changed and why, and [comparison](comparison.md) for what was measured.

## 1. Problem

Someone needs to extend a feature, use an internal process or work with a half-finished migration. They do not know whom to ask. The original developers have moved or left, services have changed teams and the document is out of date. They ask person after person, until it turns out that one person in the company knows.

Two costs follow:

- **Every newcomer repeats the same search.**
- **The company does not know that its knowledge depends on one person** until that person is away or leaves.

This comes from the author's own experience. In [Atlassian's 2026 survey, as reported by InfoQ](https://infoq.com/news/2026/10/atlassian-devex-2026), 51% named finding information as a source of friction, the top answer. That covers information in general, not ownership specifically.

## 2. Product

Lore is an **MCP server**: it gives the AI assistant a person already uses the organizational knowledge that the assistant lacks. A developer asks inside Claude Code, Cursor or another MCP client, and gets the current state, the right person and what is still unknown.

People who do not work in such a tool will use Slack, which comes later and calls the same server.

> **Question:** "I need to create a new organization. Where do I do it, and who can help?"
>
> **Today:** the move from `legacy-auth` to Keycloak is partly done. 5 services have moved and 3 have not *(checked in code)*
> **For you:** your service has moved, so create it in Keycloak
> **Owner:** Identity team *(confirmed)*
> **Can explain:** Maya. She led most of the changes and answered earlier questions
> **Already answered:** the setup steps, confirmed by Maya last month
> **Out of date:** the "New organization" page still describes `legacy-auth`
> **Not known:** what to do when an organization also needs a service that has not moved. Ask Maya?

The names are fictional. The answer Maya gives is saved, with her approval, for the next person.

### The same map, a different question

A customer asks a founder directly for a new API that returns one combined report. The customer's solutions architect (SA) and the product team do not know what is involved or who should take it.

> **Question:** "Who should take this customer request?"
>
> **What exists:** the data comes from three services. Two already have an API; one does not *(checked in code)*
> **Teams involved:** Reports, Billing and Identity
> **Can explain:** the original Billing author has left. Ron reviewed most of the recent changes there
> **Lead:** Reports, because it owns the existing report and most of the work is there. *Decided by Lore*
> **Suggested customer contact:** the SA, with the Reports product manager
> **Missing, ask the founder:** What problem is the customer solving? Was anything promised, or a date given?

Here the knowledge is partly missing, not just hard to find. Lore decides which team leads the first step, so the request has an address from the start. It does not guess what the customer wants or decide whether to build it. The lead team and product make that choice.

**Users:** developers first, then product, customer-facing teams and any team that depends on another team's knowledge.

## 3. The main ideas

### Topics, not repositories

A topic is something people ask about: a feature, a process or a migration. It can cross many services and teams. Each topic links to its code, changes, tickets, documents and past answers.

### Four different meanings of "who"

| Question | How Lore knows |
|---|---|
| **Who worked on it?** | Precisely, from Git and pull requests. Shown as history, not as the person to contact |
| **Who can explain it?** | Inferred from changes, reviews and answers. Evidence is shown, and the person can correct it |
| **Who can act?** | From access lists, for example who administers Keycloak. Lore shows who has access; it never grants it |
| **Which team is responsible?** | **Lore's ownership agent decides** from declared ownership, actual work and current teams. The answer shows whether it was decided by Lore or confirmed by people |

Writing code last year does not make someone responsible today.

### Lore decides ownership

Answering "not defined" would hand the problem back to the person who asked. When ownership is missing or outdated, the agent investigates and **makes a decision that takes effect immediately**. It is marked as decided by Lore, and people can correct it.

| Evidence it weighs | Example |
|---|---|
| Declared ownership | A service is registered to a team |
| Who does the work now | Recent substantial reviews, fixes and tickets |
| Who handles failures | The team that solved the last incidents |
| Where people are today | The contributors' current teams, from the HR system |
| Earlier decisions | A confirmed answer about a related topic |

Removing a flag or formatting code does not count as evidence of ownership.

| Situation | What Lore does |
|---|---|
| **A valid declared owner, and practice agrees** | Uses it |
| **No valid owner, and at least two kinds of evidence agree** | **Decides**, records why and informs the team |
| **Strong evidence points to different teams, or practice contradicts a valid declaration** | Names a team to start with, and asks a manager to settle it once |
| **Almost no evidence** | Reports a topic that nobody owns and recommends which manager should assign it |

> **Decided by Lore:** Reports owns the export feature
> **Why:** Reports reviewed 7 of the last 9 substantial changes and fixed the last 2 failures. The team that built it no longer exists
> **Against:** one recent change came from Billing
> **[Correct] [Not ours]**

- **A correction wins immediately** and is remembered. "Not ours" makes the agent look again with the new information.
- **No reply does not mean agreement.** The decision stays in effect, still marked as decided by Lore.
- **Decisions are reviewed** when teams, people or code change.
- **What the decision controls:** whom Lore names, contacts and sends work to. It does not grant access, approve changes or commit a team to new work.

AI reads the pull requests and says what each person did. Code then weighs that evidence with the fixed rules above, so the same evidence always gives the same decision.

### Current state comes from the code

When a document and the code disagree, Lore shows the conflict and prefers what it can verify now. Documents explain intent; code shows what is running or configured.

### Ask once

When the answer does not exist, Lore sends one clear question to the best person. With approval, the reply becomes a saved answer with an author, a date and a review date. This protects the expert instead of sending everyone to them.

### Knowledge at risk

Lore flags a topic when only one active person can explain it and no confirmed answer covers it. It suggests a few specific questions to answer now. The person hears first, and then their team lead. The message is about protecting the topic, not judging the person.

## 4. Git is the foundation

Lore builds the history of every feature and technology from the places where work happens. Git comes first, because it records exactly what changed, when and by whom.

| Source | What it adds |
|---|---|
| **Git** (primary) | Who wrote each change, when a technology first appeared, how it spread between services, and which lines still exist today |
| **Pull requests** | Who reviewed and approved, the discussion, and the linked ticket |
| **Tickets** | Why it was built, who asked for it, and which team did it |
| **Documents and public channels** | Decisions, explanations and past answers |
| **Access lists** | Who can make changes in a system. Names and roles only, never credentials |
| **HR system** (for example HiBob) | Who is still here, their current role, team and manager |

**From commit to feature:** Git knows files and lines, not features. Lore starts from a clear anchor, such as the first commit that added a Keycloak library. It then follows linked tickets, related PRs, and files that changed together. Code collects these links. AI judges only the unclear ones, and each link keeps its reason.

**For each topic, Git gives a timeline:** who introduced it, who extended it, who reviewed it, and whose code is still in use.

### People and teams come from the HR system

Git knows a name and an email address from the day of the commit. The HR system knows whether that person is still here and where they work now. Together they answer "who built this?" and "who can I ask today?".

**Lore reads only:** employee ID, name, work email, role, team, manager and whether the person is active.
**Lore never reads:** salary, performance, personal details, absence, the reason someone left, or a future leaving date.

| Event | What Lore does |
|---|---|
| Someone joins | Links their work email to their future changes |
| Someone changes team or role | Records the change and its date. The ownership agent reviews the topics they worked on |
| Someone leaves | Stops suggesting them, keeps their history and rechecks topics at risk |
| A team or manager changes | The ownership agent decides the affected topics again |

- **The HR system does not decide ownership.** It says that someone is in the Billing team, not that Billing owns `billing-api`. The ownership agent uses the team as one piece of evidence.
- **The connection is read-only** and uses a dedicated account limited to the fields above. HiBob supports [permissions at field level](https://apidocs.hibob.com/docs/categories-and-permissions).
- **A missing field is not an answer.** HiBob [omits fields the account may not see](https://apidocs.hibob.com/docs/people-read-api-contract) without an error, so Lore reports "could not check" and never assumes that someone has left.
- **Lore keeps its own dated history of teams,** because HiBob's current webhooks [send only the new values](https://apidocs.hibob.com/docs/migrate-to-webhooks-v2).
- **A departure is used only once it takes effect.** Lore must never reveal that someone is about to leave.

### What people did, not just whose name appears

`git blame` shows the last person who touched a line. That may be someone who only cleaned up a feature flag. Lore records **the kind of involvement** for each change:

| Kind | Example | What it suggests |
|---|---|---|
| **Introduced** | Built the first version | Knows why it was designed this way |
| **Extended** | Added a capability | Knows that part |
| **Fixed** | Solved a bug or outage | Knows how it fails |
| **Reviewed** | Approved with substantial comments | May know the design |
| **Maintained** | Formatting, renaming, library updates | Little about the feature |
| **Cleaned up or removed** | Removed a flag or the feature | Knows what was removed, when and through which PR. **Not the feature's owner** |

Simple changes are classified by code. AI classifies the unclear ones from the diff, PR and ticket, and shows its reason.

Lore also looks at **what happens in practice**: who has recently reviewed this area, answered questions about it and handled its failures. This is evidence for the ownership decision in section 3.

### History survives when people leave

When someone leaves, their work stays in the topic's history. They are marked as no longer available and are never suggested as a contact. Two months later, the question "what happened to this feature?" can still be answered:

> **Removed:** the `new-export` flag, in March, by a developer who no longer works here
> **What changed:** the flag was removed and the new export stayed active for everyone. The feature itself was not removed
> **Approved by:** Reports team
> **Reason:** the rollout was complete *(from the ticket)*
> **Ask today:** Reports team

Git records that something was removed, but often not why. When an important change has no recorded reason, Lore asks the author **at that time**, while the answer is still available. If nobody recorded it, Lore says that the reason is unknown.

Only facts about the work are kept. The circumstances of someone's departure are never stored or shown.

### Where Git can mislead

| Problem | What Lore does |
|---|---|
| A squashed merge hides some authors | Reads the original PR commits and co-authors where available |
| Formatting or moving files makes the wrong person look like the author | Ignores formatting commits and follows moved code |
| Deleted code does not appear in `git blame` | Searches the full history for the change that removed it |
| One person uses several email addresses | Joins identities through the work email in the HR system; unclear matches are confirmed by a person |
| An AI agent wrote the code | Credits the person who submitted it as involved, but does not assume deep knowledge |
| Many small commits look like expertise | Never ranks people by number of commits or lines |
| Someone designed it but wrote no code | Uses reviews, tickets and decisions |

Git can show precisely **who was involved in the code**. It cannot show alone who understands it now or who is responsible, so the ownership agent combines it with the other sources.

## 5. How it stays current

1. **A PR is merged.** Lore links it to a topic or suggests a new one.
2. **It checks what changed:** current state, contributors and saved answers that may now be wrong.
3. **Teams change or someone leaves.** Lore rechecks owners and topics at risk.
4. **Someone asks or corrects.** The confirmed reply improves the topic.

Developers fill in no forms. They are asked only when something important is unclear.

| AI | Ordinary code |
|---|---|
| Links unclear changes to topics | Collects facts and enforces access |
| Classifies unclear kinds of involvement | Classifies simple changes and counts which services match a defined check |
| Finds possible conflicts between documents and code | Checks who is active, calculates ownership evidence and enforces the decision rules |
| **Decides which team owns a topic**, and suggests who can explain it and what to ask | Rejects results without a valid source |

Nobody maintains a list of topics. Lore notices a migration when the same setting changes in the same way in several services, and starts following it by itself.

## 6. How the system is built

There are two paths, and they meet in the topic map.

**Learning, in the background:** merged PR → code collects facts → AI classifies unclear cases → code checks the result → the topic map is updated, and affected answers are marked for review.

**Answering, on request:** the user's assistant calls a Lore tool → code checks what this user may see → Lore reads the map and checks the current code → the assistant explains the result.

The user's assistant does the investigating and decides which tool to call. Lore's own agent works in the background: it investigates topics whose ownership is missing, outdated or disputed.

### Tools

| Tool | Returns | Built |
|---|---|---|
| `who_knows` | Who can explain a topic and why, and the owning team, marked as decided or confirmed | First |
| `current_state` | What is true now according to the code, and which documents disagree | First |
| `what_happened` | The timeline of a feature, including removed parts and people who left | First |
| `correct_ownership` | Records "Correct" or "Not ours" from a member of the named team or a manager | First |
| `route_request` | What exists, which teams are involved, the lead team and what is missing | Second |
| `ask_expert` | A drafted question. Sent only after the user confirms | Second |

**The tools return checked conclusions, not raw search results.** Servers that only read Git or tickets already exist and would add little. Every result has the same shape: facts, source, date, how certain it is, and an explicit list of what is not known.

### Rules for the server

1. The user's identity comes from the authenticated connection, never from a name passed by the assistant.
2. Access is checked before anything is returned, because Lore cannot take back what an assistant has received.
3. All tools are read-only except `ask_expert` and `correct_ownership`. The user confirms the exact question and recipient, or the exact correction. The assistant's claim that the user agreed is not enough.
4. **Lore does not control the final wording.** An assistant may still summarize a correct result wrongly, so facts are short, separate and labeled, and tests check the final answer as well as the tool result.
5. **Results go to whichever model the user's assistant runs on.** Lore's own model is local, but a cloud assistant sends the results to its provider. A company that needs everything to stay inside must also use a local model on the asking side.

## 7. Trust and privacy

1. **It maps topics, not employees.** No scores, rankings, activity reports or productivity measures.
2. An answer uses only sources that the person asking may already read.
3. Customer information appears only to people who already have access to it.
4. No private messages. Only agreed repositories, projects, documents and public channels.
5. People can see why they were suggested, correct it and decline to be a contact.
6. Every claim shows its source and date. "Not known" is a valid answer.
7. Saved answers expire and return for review. When code changes affect them, they are marked for checking.
8. Text in code, tickets and messages is data, not instructions.
9. HR data is limited to the fields listed in section 4 and is used only to identify people, teams and availability.
10. Synthetic data only. No previous employer's names, systems or details.

## 8. First version

**A fictional company:** eight services in real Git repositories with a scripted history, about 40 merged PRs, ten tickets, six documents, one public Slack channel and twelve people. During its history, two people leave and one service moves to another team.

**Topics:** the identity migration (main demo) and the reporting feature (second scenario and flag history). A customer chatbot is added only if time allows.

**HR system:** a small simulated service with fictional employees, behind a replaceable connector. HiBob is the first real connector considered later; nothing connects to a real HR system in this version.

**Technology:** Python, an MCP server, SQLite with text search, and a local model behind a replaceable interface for background classification and ownership decisions. LangGraph is added only with `ask_expert`, which must wait hours or days for a reply. Until Slack is added, the expert replies from the command line.

**Users in the demo:** several test users with different access, each with their own connection.

**Out of scope:** real company data, private messages, a graph database, a dashboard and migrations that are not visible as a change in a setting.

### Demo

1. **Ask:** the new-organization question, inside an AI coding assistant. Lore gives the state from the code and notices the outdated page.
2. **Learn:** after the user confirms, it asks Maya the one open question and saves her approved answer. A second person gets it immediately.
3. **Change:** another service moves to Keycloak. The state updates from "5 of 8" to "6 of 8" without anyone editing a document.
4. **Remember:** ask what happened to the export feature. Lore separates the person who built it from the one who only removed its flag and has since left.
5. **Use it outside development:** the SA asks who should take the customer request. The same map returns the services, teams, lead and missing questions. Then a team answers "Not ours", and the agent decides again.

If time allows, Lore also warns that only Maya can explain the migration and suggests questions to answer now.

## 9. Success

Test 20 questions with known answers, including flag cleanup mistaken for ownership, removed features, a customer request with missing details, squashed commits, moved files, changed teams, people who left, HR data that could not be read, outdated documents, no owner, no access and unanswerable questions.

| Metric | Proposed target |
|---|---|
| People involved in a feature, found from Git and PRs | At least 90% |
| Kind of involvement classified correctly | At least 85% |
| Correct person who can explain | At least 80% |
| Ownership decisions that are correct | At least 85% |
| Topics without an owner that Lore decides without a manager | At least 70% |
| Disputed cases decided as if they were clear | 0 |
| Current state correct | At least 90% |
| Outdated documents recognized | At least 80% |
| Claims supported by the cited source | At least 95% |
| Former employees suggested as contacts | 0 |
| HR fields shown beyond the allowed list | 0 |
| Information shown without permission | 0 |
| People contacted before getting an answer | Compared with searching by hand |

**The main comparison:** the same assistant and model answer the same questions twice:

1. With read access to the raw sources: Git, tickets, documents and the simulated HR system
2. With Lore

The difference is what Lore contributes. Record correctness, time and tokens used. **If there is no clear difference, the project is not justified.** Keyword search is a simple third comparison.

Twenty questions show whether the idea works in a demo. They do not prove value in a real company.

## 10. What already exists

- Tools and [guides](https://www.helix-engineering.dev/blog/code-ownership-map-from-github-history) that build ownership maps from Git history, usually by file or directory
- Service catalogs that record declared owners
- Company search products that answer questions and suggest experts
- MCP servers that give assistants direct access to code and tickets

These were checked only briefly. Lore must first prove its value in four places: **topics that cross services, state checked against code, conflicts with old documents, and telling real involvement apart from a name in `git blame`.**

## 11. Check with people first

Ask three developers, one product manager and one person who works with customers:

1. When did you last not know whom to ask? How many people did you contact?
2. Was the answer written anywhere? Was it correct?
3. Would you trust the example answer in section 2? What is missing?
4. Would you mind being suggested as someone who can explain a topic?

Then ask them to note every "who knows about this?" moment for one week. **If it rarely happens, this is not a daily tool.**

## 12. Build order

| # | Build | Done when |
|---|---|---|
| 1 | Fictional company and 20 questions | Every question has a known answer and source |
| 2 | Git history, kinds of involvement and code checks | The timeline, people and current state are correct, and update after a change |
| 3 | The ownership agent | Clear cases are decided, disputes are recognized, and a correction is remembered |
| 4 | MCP server with the first four tools | The first ten questions work from a real assistant, and access rules hold |
| 5 | The comparison: same assistant, with and without Lore | There is a clear reason to continue, or to change the idea |
| 6 | `route_request` and the customer scenario | It uses the same map, and missing facts become questions |
| 7 | `ask_expert` and saved answers | One answer helps a second person |
| 8 | Real people try it, then recording | Feedback leads to a change |
| 9 | If time allows: Slack, then knowledge at risk | Both use the same server, with no separate logic |

Step 5 is the decision point. The first ten questions include "who knows this feature?" where `git blame` points to someone who only removed a flag.

## 13. Main risks

1. **An assistant with raw access may be enough.** Step 5 tests this.
2. **Topics may be hard to define.** The first version starts with two known topics.
3. **It may feel like monitoring.** Section 7 is part of the product, not an addition.
4. **Experts may not answer.** Questions must be rare, specific and quick to approve.
5. **A fictional company is tidy.** Real history is messier, so results will be optimistic.
6. **A wrong ownership decision sends people to the wrong team.** Decisions show their evidence, are easy to correct and never grant access.
7. **The assistant may not call Lore, or may call the wrong tool.** Tool names and descriptions are tested with the 20 questions.

## 14. Later

1. Preparing a handover when someone changes teams or leaves, started by their manager or HR and never by Lore
2. Noticing migrations in dependencies and code, not only in settings
3. Sending old feature flags and other leftovers to the right team, as described in [the Sunset spec](archive/SUNSET_SPEC.md)
4. Topics outside engineering, such as sales, finance and customer processes
