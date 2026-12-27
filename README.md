# Lore

**Who is responsible for this service? Who can explain it? Is this document still true?**

In a growing company the records answer these questions wrongly. Teams close, people move, and `git blame` shows who cleaned up the code, not who understands it.

Lore works out the answers from what really happened: Git, pull requests, tickets, Slack, documents and the HR list. It can read an invented company, or a real project from GitHub. It runs on your computer with a small local model, and an AI assistant can ask it through MCP.

> A working prototype. All companies, people and data here are invented.

![The map after Maya Levin left the invented company. Two services have no team now, and Lore lists four things that need attention.](docs/images/map.jpg)

*Maya leaves the company. Only the HR list changed, and Lore found the rest: open access, code that nobody understands, and two services with no team.*

## See it in three minutes

You need a Mac or Linux computer with [uv](https://docs.astral.sh/uv/) and Git.

```bash
uv run python company/chat.py    # a live map, a chat, and how Lore is built
uv run python company/demo.py    # the same story in the terminal
```

**The AI model is optional here.** Without it, Lore uses answers that the model gave earlier for this company, and says so on the screen. Everything else really runs. To ask your own questions and write your own events, install [Ollama](https://ollama.com) and the model (5 GB):

```bash
ollama pull qwen3:8b
```

**Choose what Lore reads** at the top of the page:

| | Needs | What you see |
|---|---|---|
| **An invented company** | Nothing more | The full story: teams, tickets, Slack, people who leave, warnings |
| **A real project from GitHub** | [`gh`](https://cli.github.com), signed in | Who to ask about a folder or a file, and what depends on one person |

For a real project, write any `owner/name`, or use the suggested [llama.cpp](https://github.com/ggml-org/llama.cpp). Lore only reads from GitHub, and the result stays on your computer. More in [open source](docs/open-source.md).

The two commands above build a small company in a temporary folder. In it, Lore:

1. Finds the responsible team, although the record names a team that no longer exists
2. Finds who can explain a feature, and skips the person who only removed old code and left
3. Asks a manager the only two questions that it could not settle alone (terminal only)
4. Notices by itself what changed after a merge: who understands the new code, and what depends on one person
5. Reacts to a merge or a Slack message that you write yourself (browser only, needs the model)
6. Notices what breaks when someone leaves: open access, services with no team, code that nobody understands (browser only)
7. Finds in Slack the missing reason for a change
8. Hears when someone writes that they are no longer responsible, and says who should choose the next person (browser only)

![A question in the chat: which team should fix the report export? Lore answers Reports, and says that the company's record names a team that does not exist.](docs/images/ask.jpg)

*The company's record is wrong. Lore answers from what people really did, and says so.*

## How it works

```
Git, pull requests, tickets, Slack, documents, HR
        |
        v
  Rules decide the clear cases
        |
        v
  A local model reads the unclear ones, and code checks its quotes
        |
        v
  Decisions with sources: responsible team, who understands, what is true today
        |
        v
  MCP server for an AI assistant, and a command line
```

![How Lore is built: sources, analysis with rules and a local model, facts, and Claude and people. In this run rules decided 14 cases and the model 6.](docs/images/how-it-is-built.jpg)

- **It works alone.** People are asked once, during the setup. After that Lore updates after every merge
- **Every answer has a source.** "Not known" is a valid answer
- **It keeps what it learned.** When Git is missing, Lore answers from its last good update and says that the answer may be old
- **People win.** A correction is always possible, and it is remembered

## Does it help?

I compared the same AI assistant with and without Lore. **Lore did not make the answers more correct.** It made them faster and cheaper.

| | Without Lore | With Lore |
|---|---|---|
| Small company, 10 questions | 8 right, 2 debatable | 10 right |
| Large company, 16 questions | **16 right** | 11 right |
| Large company, 10 hard questions asked twice, with Lore *added* to the files | 19 of 20 right | 20 of 20 right, 31% fewer input tokens |

So I changed direction. Lore should not compete with search. It should do what a search does not: notice a change when nobody asks, and remember what people decided. That it is useful in a real company is not proven yet.

Lore also searches for the missing reasons behind changes. In 10 final cases it was right in 9. My first plan was an agent that searches in several rounds, but the extra rounds found nothing new, so I removed them.

Details and limits: [comparison](docs/comparison.md) and [decisions](docs/decisions.md).

## Use it

```bash
uv run python company/build.py              # create the small company in build/ (without the model: add --saved)
uv run lore owners                          # which team is responsible for each service
uv run lore people reports-api              # what each person did in it
uv run lore history reports-api             # what happened in one service
uv run lore state                           # migrations, and how far they are
uv run lore gaps                            # important changes, and why they were made
uv run lore overview                        # what needs attention in the whole company
uv run lore setup                           # once: what Lore could not settle, and who can answer
uv run lore not-ours reports-api --as michal   # correct a decision (also: confirm, assign)
uv run lore watch                           # update after every merge, and print what changed
uv run python -m unittest discover tests    # run the checks
```

`.mcp.json` connects Lore to Claude Code. Open Claude Code in this folder, approve the `lore` server, and ask, for example, "Who can help me with Keycloak?"

Claude Code can also read the files in this folder. To see what Lore knows by itself, start it with only Lore's tools:

```bash
claude --tools "" --mcp-config .mcp.json --strict-mcp-config
```

### Connect Slack

Lore can read public channels that you choose. It cannot write, and it cannot see private channels or direct messages.

1. Create an app at [api.slack.com/apps](https://api.slack.com/apps) from the manifest [docs/slack-app.yaml](docs/slack-app.yaml), install it, and copy the **Bot User OAuth Token**
2. In every channel that Lore may read, write `/invite @Lore`
3. Connect. Lore asks for the token and keeps it outside the project, readable only by you. Or set `LORE_SLACK_TOKEN`

```bash
uv run lore slack connect engineering help   # choose the channels, and read them
uv run lore slack link you@example.com tamar   # when HR has another email for this person
uv run lore slack status                     # what is read, and when that last worked
uv run lore slack read                       # read again now
uv run lore slack disconnect                 # delete the token and the messages
```

After that `lore watch` and the MCP server read Slack again every 10 minutes. A person is recognized by the email in the HR list. Messages of others are shown, but never decide who is responsible. What Lore quotes reaches your AI assistant's provider, so get approval for the channels first.

| Tool | What it answers |
|---|---|
| `who_knows` | Who can explain this, and who has access |
| `who_is` | Who a person is, what they understand, asked for and changed lately, and who is in a team |
| `responsible_team` | Which team is responsible, and how we know |
| `current_state` | Which services have moved, and which documents are out of date |
| `what_happened` | What changed, who did what, and why |
| `recent_changes` | What Lore noticed lately |
| `company_overview` | Ownership, access, knowledge at risk, old documents |

## What is missing for a real product

- A connection to GitHub and an HR system. Today Lore reads those from local files and repositories
- A real sign-in. `--as` believes whoever runs the command
- Permissions for reading. Today everyone sees everything. People should get only answers whose sources they may open
- A test on data that was not invented for this project
- Better protection from text that tries to give the model orders

## Where things are

| Path | What it is |
|---|---|
| `src/lore/` | Lore itself |
| `company/` | The invented companies and the correct answers. **Lore never reads this folder** |
| `build/` | What Lore may read. Generated, not in Git |
| `tests/` | Automated checks |
| `evals/` | Comparisons and cases for the model, with all the replies |
| `docs/` | [Specification](docs/SPEC.md), [decisions](docs/decisions.md), [comparison](docs/comparison.md) |
