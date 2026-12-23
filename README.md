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
- [x] Checking the current state in the code, for any topic in `topics.yaml`
- [ ] Classifying what each person did
- [ ] Deciding which team owns a topic
- [ ] MCP server
- [ ] Comparing the same assistant with and without Lore

## Run it

You need [uv](https://docs.astral.sh/uv/) and Git.

```bash
uv run python company/build.py              # create the fictional company in build/
uv run lore state                           # what is true today, checked in the code
uv run lore history reports-api             # what happened in one service
uv run python -m unittest discover tests    # run the checks
```

## Where things are

| Path | What it is |
|---|---|
| `src/lore/` | Lore itself |
| `topics.yaml` | What Lore checks in the code. Edit this file to follow something new |
| `company/` | The fictional company and the correct answers. **Lore never reads this folder** |
| `build/` | What Lore is allowed to read. Generated, not in Git |
| `tests/` | Automated checks |
| `docs/SPEC.md` | The full specification |
| `docs/decisions.md` | What was decided and why |
| `docs/archive/` | Earlier ideas that led here |
