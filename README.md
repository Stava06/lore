# Lore

Lore answers three questions that are hard to answer inside a company:

- **What is true today?** Checked in the code, not only in old documents.
- **Who can explain it?** Based on what people did, not on whose name is in `git blame`.
- **Which team is responsible?** Including when the record is missing or out of date.

It will be an MCP server, so people can ask from the AI assistant they already use.

**Status:** early work in progress. All companies, people and data here are fictional.

## Progress

- [x] A fictional company: 12 people, 8 services, 10 pull requests and 10 questions with known answers
- [x] Reading Git history and linking each commit to a person
- [x] Noticing migrations in Git and checking in the code how far they are
- [x] Classifying what each person did: clear cases, without AI
- [x] Classifying the unclear cases with a local model
- [x] Deciding which team is responsible for each service
- [x] Letting a team correct a decision, and remembering it
- [x] MCP server with read-only tools
- [ ] Correcting a decision from the assistant
- [x] First comparison with and without Lore: cheaper and faster, [not clearly more correct](docs/comparison.md)
- [x] A [large company](company/large/README.md): 42 services, 474 pull requests and 16 questions written in advance
- [x] Second comparison: [Lore was faster and cheaper, but less correct](docs/comparison.md) (11 of 16, against 16 of 16)
- [x] Using clear Slack messages in the ownership decision
- [x] Returning review comments and Slack conversations that may explain a change
- [x] Ten [harder questions](company/large/hard_questions.yaml) about the whole company, written in advance
- [x] A tool for questions about the whole company
- [x] Third comparison: with Lore beside the raw files, [as correct, faster and cheaper](docs/comparison.md)
- [x] Updating automatically after every merge to a local copy of the repositories
- [x] Searching for missing reasons, and saying "not known" when nothing is written
- [x] A setup that asks once, and only what Lore could not settle alone
- [ ] Starting the update from a real GitHub webhook

## Run it

You need [uv](https://docs.astral.sh/uv/), Git, and [Ollama](https://ollama.com) with the `qwen3:8b` model. Without the model Lore still works, and the unclear cases stay unclear.

```bash
uv run python company/build.py              # create the fictional company in build/
uv run lore state                           # migrations Lore noticed, and how far they are
uv run lore history reports-api             # what happened in one service
uv run lore people reports-api              # what each person did in it
uv run lore owners                          # which team is responsible for each service
uv run lore not-ours reports-api --as michal   # a team corrects a decision (also: confirm, assign)
uv run lore setup                           # once: what Lore could not settle, and who can answer
uv run lore setup --as tamar                # answer the questions for one person
uv run lore gaps                            # important changes, and why they were made if it is written
uv run lore watch                           # update after every merge, and print what changed
uv run python -m unittest discover tests    # run the checks
```

### See an automatic update

Keep `uv run lore watch` running in one terminal. In another, run `uv run python company/merge.py`, which merges one more pull request. A few seconds later the first terminal prints:

```
billing-api: moved (Replace legacy-auth with Keycloak)
```

`uv run python company/build.py` returns to the original company.

## Ask from an AI assistant

`.mcp.json` connects Lore to Claude Code. Open Claude Code in this folder, approve the `lore` server, and ask:

- Who can help me with Keycloak?
- Which team is responsible for organizations-api?
- What happened to the new-export flag, and why was it removed?

| Tool | What it answers |
|---|---|
| `who_knows` | Who can explain this, and who has access |
| `responsible_team` | Which team is responsible, and how we know |
| `current_state` | Which services have moved, and which documents are out of date |
| `company_overview` | What needs attention: ownership, access, knowledge at risk, old documents |
| `recent_changes` | What Lore noticed lately, without being asked |
| `what_happened` | What changed, who did what, and what may explain why |

## Where things are

| Path | What it is |
|---|---|
| `src/lore/` | Lore itself |
| `company/` | The fictional company and the correct answers. **Lore never reads this folder** |
| `build/` | What Lore is allowed to read. Generated, not in Git |
| `tests/` | Automated checks |
| `evals/` | Cases for comparing models |
| `docs/SPEC.md` | The full specification |
| `docs/decisions.md` | What was decided and why |
| `docs/archive/` | Earlier ideas that led here |
