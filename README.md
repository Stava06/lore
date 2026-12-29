# Lore

**Who is responsible for this service? Who can explain it? Is this document still true?**

In a growing company the records answer these questions wrongly. Teams close, people move, and `git blame` shows who cleaned up the code, not who understands it.

Lore works out the answers from what really happened: Git, pull requests, tickets, Slack, documents and the HR list. The demo is an invented company, and its code can come from a real project on GitHub. It runs on your computer with a small local model, and an AI assistant can ask it through MCP.

> A working prototype. All companies, people and data here are invented, apart from the code of a GitHub project that you choose to import.

![The map after Maya Levin left the invented company. Two services have no team now, and Lore lists four things that need attention.](docs/images/map.jpg)

*Maya leaves the company. Only the HR list changed, and Lore found the rest: open access, code that nobody understands, and two services with no team.*

## See it in three minutes

You need a Mac or Linux computer with [uv](https://docs.astral.sh/uv/) and Git.

```bash
uv run python company/chat.py    # a live map, a chat, and how Lore is built
uv run python company/demo.py    # the same story in the terminal
```

**The AI model is optional here.** Without it, Lore uses answers that the model gave earlier for this company, and says so on the screen. Everything else really runs. Your own questions work too, read by simple rules: name a service or a feature. For free questions, other languages and your own events, install [Ollama](https://ollama.com) and the model (5 GB):

```bash
ollama pull qwen3:8b
```

**Choose where the code comes from** at the top of the page:

| | Invented services | A real project on GitHub |
|---|---|---|
| Code, pull requests, reviews | Written for this demo | Real. New ones arrive by themselves, checked every minute |
| People on the map | Invented | The real contributors, with their GitHub names |
| Slack, tickets, documents, access | An invented company | The same invented company, next to the project |
| Needs | Nothing more | [`gh`](https://cli.github.com), signed in |

Write any public `owner/name`, or use the suggested [llama.cpp](https://github.com/ggml-org/llama.cpp). Rules answer within seconds, and the local model reads the unclear cases in the background, which takes about half an hour the first time for 50 pull requests. Its answers are kept, so the next start is fast. Lore only reads from GitHub. The names and the results stay on your computer, and the invented people never get credit for real work. More in [open source](docs/open-source.md).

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

![Six sources lead into Lore, and three questions come out: who can explain it, who is responsible, and what is true today. The example is a pull request: a local model reads it, and code checks its quote.](docs/images/how-it-is-built.jpg)

*The tab "How it is built". Choose a source or a question, and see a real example from the company on the screen.*

- **Rules first.** They decide the clear cases: 14 of 20 in the small company
- **A local model for the rest.** It must copy a quote, and code checks that the quote is really there
- **Every answer has a source.** "Not known" is a valid answer. An AI assistant gets the same answers through MCP
- **It works alone.** People are asked once, during the setup. After that Lore updates after every merge
- **It keeps what it learned.** When Git is missing, Lore answers from its last good update and says that the answer may be old
- **People win.** A correction is always possible, and it is remembered

## Does it help?

**It finds the right person more often than the Git history does.** I went back in time in a real project, [llama.cpp](https://github.com/ggml-org/llama.cpp). For each of 927 changes, Lore saw only what came before it and said who to ask. Then I looked who really reviewed it.

| | First name was right | One of the first three |
|---|---|---|
| **Lore** | **69%** | **89%** |
| Git history: who wrote the most in these files | 43% | 65% |
| Who changed the files last | 23% | 43% |

The rules and the numbers were fixed before this part was measured. Lore wins because it also learns from reviews, and looks at files instead of whole services. A simple count that does both is just as good, so the idea matters and not my exact formula. This is one project. Details: [who to ask](docs/who-to-ask.md).

To see it live, choose a real project on the page and open the tab **Look back**.

**It finds the change that a question is about.** I gave Lore 118 titles of real issues, written by other people. The change that fixed the issue was one of its first five results in 79%. With my first search it was 53%. Details: [search](docs/search.md).

**It did not make an AI assistant more correct, only faster and cheaper.** I compared the same assistant with and without Lore:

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
uv run lore ask reports-api/export.py       # who to ask about some files, best first
uv run lore owners                          # which team is responsible for each service
uv run lore people reports-api              # what each person did in it
uv run lore history reports-api             # what happened in one service
uv run lore state                           # migrations, and how far they are
uv run lore gaps                            # important changes, and why they were made
uv run lore overview                        # what needs attention in the whole company
uv run lore setup                           # once: what Lore could not settle, and who can answer
uv run lore not-ours reports-api --as michal   # correct a decision (also: confirm, assign)
uv run lore watch                           # update after every merge, and print what changed
uv run python -m unittest discover tests    # run the checks, about 4 minutes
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

The page in the browser uses the connection too. It reads the channels every 15 seconds, and anyone who sees the page can see quotes from them. To leave Slack out: `uv run python company/chat.py --no-slack`.

After that `lore watch` and the MCP server read Slack again every 10 minutes. A person is recognized by the email in the HR list. Messages of others are shown, but never decide who is responsible. What Lore quotes reaches your AI assistant's provider, so get approval for the channels first.

| Tool | What it answers |
|---|---|
| `who_to_ask` | Who to ask about these files, or who should review a change of them |
| `connected_services` | What a service needs, and what may stop when it stops, with the line of code |
| `who_knows` | Who can explain this, and who has access |
| `who_is` | Who a person is, what they understand, asked for and changed lately, and who is in a team |
| `responsible_team` | Which team is responsible, and how we know |
| `current_state` | Which services have moved, and which documents are out of date |
| `what_happened` | What changed, who did what, and why |
| `recent_changes` | What Lore noticed lately |
| `company_overview` | Ownership, access, knowledge at risk, old documents |

## What is missing for a real product

- A connection to a company's own GitHub and HR system. The demo can read a public GitHub project, and `lore` itself still reads local files and repositories
- A real sign-in. `--as` believes whoever runs the command
- Permissions for reading. Today everyone sees everything. People should get only answers whose sources they may open
- A test on more real projects. In llama.cpp Lore finds a reviewer well, but deciding on one responsible person for a folder does not work there yet: it settled 2 of 22. See [open source](docs/open-source.md#results)
- Better protection from text that tries to give the model orders

## Where things are

| Path | What it is |
|---|---|
| `src/lore/` | Lore itself |
| `company/` | The invented companies and the correct answers. **Lore never reads this folder** |
| `sources/` | Reads a public GitHub project |
| `build/`, `build-github/` | What Lore may read. Generated, not in Git |
| `tests/` | Automated checks |
| `evals/` | Comparisons and cases for the model, with all the replies |
| `docs/` | [Specification](docs/SPEC.md), [decisions](docs/decisions.md), [comparison](docs/comparison.md), [who to ask](docs/who-to-ask.md), [search](docs/search.md) |
