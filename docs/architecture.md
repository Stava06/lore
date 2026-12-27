# Architecture

How Lore is built today. The goal is in the [specification](SPEC.md), and the reasons behind each choice are in the [decisions](decisions.md).

## In short

Lore reads the places where work happens, decides what is true, and saves it as facts with a source. An AI assistant asks for these facts through MCP. When a source changes, Lore decides again and saves what is different.

It is one Python program and one SQLite file. The analysis runs on one computer, with a small local model.

```mermaid
flowchart TB
    subgraph Sources
        git["Git repositories"]
        work["Pull requests, tickets,<br/>Slack, documents"]
        org["People, access,<br/>registered owners"]
    end
    subgraph Analysis [" "]
        rules["Rules<br/>decide the clear cases"]
        model["Local model<br/>reads what is left"]
        check["Code checks<br/>the model's answer"]
        decide["Rules decide<br/>who is responsible"]
    end
    db[("lore.db<br/>facts and sources")]
    subgraph Answers
        mcp["MCP server<br/>7 read-only tools"]
        cli["Terminal commands"]
    end
    people["People<br/>correct a decision"]

    git --> rules
    work --> rules
    org --> rules
    rules --> model --> check --> decide
    rules --> decide
    decide --> db
    db --> mcp --> assistant["Claude Code"]
    db --> cli
    people --> cli
    cli -- "corrections" --> db
```

## The parts

| Part | What it does | Files in `src/lore/` |
|---|---|---|
| Reading | Reads Git, and the JSON files that stand in for GitHub, Slack, HR and the other systems | `collect.py`, `repos.py` |
| Current state | Finds migrations, and checks in the code which services have moved | `detect.py`, `state.py` |
| Understanding people | Decides what each person did: built, fixed, designed, or only approved | `classify.py` (rules), `understand.py` (model) |
| Listening | Finds in Slack which team is responsible, and who stepped back | `statements.py`, `personal.py` |
| Reasons | Searches for why important changes were made | `gaps.py` |
| Ownership | Decides which team is responsible | `ownership.py`, `corrections.py`, `setup.py` |
| Updating | Runs everything in order, and notices what is different | `pipeline.py`, `changes.py` |
| Answering | Builds the answers, and gives them to an assistant or a person | `answers.py`, `overview.py`, `conversations.py`, `server.py`, `__init__.py` |
| Storage and model | Keeps the tables, and talks to Ollama | `database.py`, `model.py` |

The map and the chat are in `company/chat.py`. They are for showing Lore and are not part of it.

## From a merge to an answer

Example: Noa merges a new file into `chat-api`.

1. **Notice.** Lore makes a fingerprint of all the sources: the content of every file and the newest commit of every repository. It checks this every 5 seconds, and before every answer from the MCP server.
2. **Read.** What Git said about old commits is saved, so only the new commit is read.
3. **Rules first.** She added a new file, so a rule decides that she built something. No model is needed.
4. **Model for the rest.** A review such as "What about night shifts?" needs reading. The local model chooses one kind from a closed list and must copy a quote. Code checks that the quote is really in the source. If it is not, the case stays "unclear".
5. **Decide.** The decisions are made again for the whole company, because one merge can affect several services.
6. **Compare.** Lore compares the result with the one before, and saves what is different: "only Noa understands this file".
7. **Replace.** All of this happens on a copy. The copy replaces the database at the end, so nobody sees half an update.

## How Lore decides who is responsible

The first line that fits decides:

1. **A person corrected or confirmed it.** People always win.
2. **Someone who may speak for a team said so in Slack.** Taking a service from a team that still exists needs that team's manager.
3. **The registered team still exists.** It stays. If the work clearly points to another team, Lore says that a manager should decide.
4. **The work itself.** Building, fixing, reviewing and tickets are counted by the team each person is in today. At least two kinds must agree and none may disagree. Otherwise Lore suggests a team and says that a manager should decide.

People who left, cleanups and approvals without a comment do not count.

## What the model does, and what it does not do

The model is `qwen3:8b`, through Ollama. It has four small jobs:

- What did this person do in this change?
- Does this message say which team is responsible?
- Does this person say that they started or stopped being responsible?
- Which sentence is the reason for this change?

It does not decide who is responsible, and it does not write the answers. It has no tools and cannot change anything. Its answers are saved, so the same text is not read twice. The chat for showing Lore also uses it, to understand what a question is about.

**If the model is not running**, the rules still work. The other cases stay unclear, the answer says so, and Lore tries again later.

## What is saved

| Kind | Tables | When the sources change |
|---|---|---|
| Facts from the sources | `people`, `services`, `commits`, `pull_requests`, `changed_files`, `setting_changes`, `files_today`, `settings_today` | Written again |
| Conclusions | `topics`, `state`, `involvement`, `statements`, `personal`, `reasons`, `ownership` | Decided again |
| What people said to Lore | `corrections`, `setup`, `questions` | **Kept** |
| Memory | `noticed`, `git_answers`, `model_answers` | **Kept** |

`collected` holds the fingerprint, the time and a summary of the last update.

SQLite is enough because the questions are about the whole company. "Which services have no team?" must check all of them, and a search by similarity can miss one.

## Failures

| What happens | What Lore does |
|---|---|
| The history of a service is missing | Stops the update, answers from the last good one, and says that the answer may be old |
| An update fails in the middle | Keeps the previous database and tries again |
| Two Lore programs run together | One writes at a time |
| Lore's own code was updated | `lore watch` stops, so an old version does not write over a new one |

## Trust

- **The tools are read-only.** An assistant cannot change what Lore knows. Corrections are made in the terminal
- **Texts are information, not orders.** Everything the model reads was written by others. It can only choose from a closed list, and code checks the result. This lowers the risk but does not remove it
- **The analysis is local, the answers are not.** What a tool returns goes to the assistant, and may include text from a pull request or from Slack
- **No sign-in and no read permissions yet.** `--as` believes whoever runs the command, and everyone sees everything

## What would change in a real company

| Today | In a real product |
|---|---|
| Local copies of the sources | Connections to GitHub, Slack, HR and access systems |
| A check every 5 seconds | A webhook that calls the same function, `prepare()` |
| `--as <id>` | The company's sign-in |
| Everyone sees everything | People get only answers whose sources they may open |
| One SQLite file on one computer | A shared server, and probably a server database |
| All decisions are made again after a merge | Only what the merge affects, if the company is large |

The largest test had 42 services and 52 people, all invented. Lore was not tested on a real company.
