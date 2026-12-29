# Lore on a real open-source project

All other data in this repository is invented. Here Lore reads a real project from GitHub, and its answers are compared with the owners that the project lists itself.

## The project
[ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp), MIT licence. Eight projects were checked.

| What is needed | llama.cpp |
|---|---|
| One commit for each pull request, with its number | Yes |
| Different owners for different folders | 92 lines in CODEOWNERS |
| Owners who are people | Yes. Some lines name a team, but the same file lists the members |
| Written reviews | About half of the pull requests have a written comment by another person |
| Enough recent work | 2,501 merged pull requests in three months |

- **apache/arrow** was the second choice: it has fewer areas, and one person owns many of them
- **apache/airflow, vLLM, CPython and the OpenTelemetry collector** are bigger, so 500 pull requests give very few for each area
- **Ruff** names mostly teams, and **opentelemetry-python-contrib** has a different file format and little recent work

## How the import works

```bash
uv run python sources/github.py owner/name --prs 500 --into build-github
```

It needs `gh`, signed in. It only reads from GitHub. Every page is saved, so a second run downloads nothing again, and an interrupted one continues. No code of the project is checked out or run.

- **A folder is a service.** Every top-level folder is an area. A subfolder, up to three levels deep, is an area of its own when at least 2% of the pull requests changed it. The areas come from the work, never from the list of owners. If the project has Compose files or Dockerfiles, the services in them are areas too, with the names that the project gave them
- **One pull request can be in several areas.** Each area gets its own small Git history with only its files. A pull request that changes three areas is one commit in each. A comment on a file counts only in the area of that file, and a general comment or an approval counts in all of them
- **People are GitHub logins.** There are no real email addresses. Bots are left out
- **Nobody "left".** GitHub does not say who works on a project today. The list holds whoever took part in the imported period, all of them active. Someone quiet is simply not in it
- **Everyone is a team of one.** The teams are not public, and taking them from CODEOWNERS would give away the answer. So where Lore names a team, it names a person here
- **A linked issue is a ticket.** There is no Slack and there are no documents or access lists. Conversations below a pull request, outside its reviews, are not imported
- Long descriptions and comments are cut, because the model can read only so much
- **`--update` adds only what is new**, and keeps the same areas. An interrupted update changes nothing

The page (`company/chat.py`) uses the same import, and shows the real contributors with their GitHub names. The invented people stay next to them, with Slack, tickets and access lists. See number 37 in [decisions](decisions.md). The comparison below reads the project alone.

### Hiding the answer
- CODEOWNERS, OWNERS, MAINTAINERS and AUTHORS files are removed from every commit of the history. Lore's repositories hold no trace of them
- In titles, descriptions, comments and issues, every line with "code owner" or "maintainer" is hidden
- Requests for a review are not imported, because GitHub sends them to the owners by itself

One trace cannot be removed: because GitHub asks the owners for a review, they review more. This helps Lore, and also the simple methods that count reviews.

## How it is compared
**These rules were written and committed before the first result was seen.** The results are below.

**What is compared.** People, not teams: is the person whom Lore names one of the listed owners?

**Which areas count.** An area is measured when both are true:
- One list of owners covers more than half of its files today. The last matching line of CODEOWNERS wins, as on GitHub. Members of a team are taken from the comment in the same file
- At least 3 imported pull requests changed it

**Who is named.** Lore's own order of people who understand an area, the one that it uses to suggest whom to ask. It is compared with three simple methods on the same pull requests:

| Method | How it orders people |
|---|---|
| Most pull requests | Who wrote the most pull requests in the area. **The main comparison** |
| Took part most often | The same, but also counts every review. This is Lore without understanding |
| Most active in the project | The same people for every area |

Equal counts are ordered by login, for all methods.

**What is counted.**
1. The main number: in how many areas is the first name a listed owner?
2. In how many is an owner among the first three, and anywhere in the list?
3. Lore's single decision about who is responsible: right, wrong, or not known. "Not settled" counts as not known

**When Lore is better.** When it has more right first names than most pull requests, and a sign test on the areas where only one of the two is right gives less than 0.05. Otherwise there is no proven difference.

**Two runs.**
- With the local model: the newest 250 pull requests. One answer takes about 8 seconds here, so all 500 would take about three hours
- Rules alone, without the model: all 500, and also the same 250

Lore is not changed after seeing the results. If something has to be corrected, both numbers are reported.

## Results
**Lore was not better than counting.** By the rule above there is no proven difference between Lore and the simple methods, and one simple method had more right answers.

With the local model, on the newest 250 pull requests. 22 of the 36 areas could be measured.

| | Lore | Most pull requests | Took part most often | Most active in the project |
|---|---|---|---|---|
| The first name is a listed owner | 12 | 12 | **15** | 8 |
| An owner among the first three | 17 | 16 | **18** | 9 |
| An owner anywhere in the list | 18 | 18 | 21 | 22 |
| Only Lore is right | | 1 | 2 | 7 |
| Only this method is right | | 1 | 5 | 3 |
| Chance (below 0.05 is a proven difference) | | 1.0 | 0.45 | 0.34 |

**One responsible person.** Lore decided in 2 areas, and both were right. In the other 20 it said that it is not settled.

**Rules alone, without the model:**

| The first name is a listed owner | Areas | Lore | Most pull requests | Took part most often |
|---|---|---|---|---|
| The same 250 pull requests | 22 | 9 | 12 | 15 |
| All 500 | 26 | 10 | 15 | **22** |

On all 500, "took part most often" was right in 12 areas where Lore was wrong, and never the other way round (chance 0.0005). Here Lore without the model is clearly worse. In 8 of the 26 areas it named nobody, because unclear cases are not counted.

### What this means
- **Reading what people did gave no advantage here.** It does not name a listed owner more often than counting pull requests
- **The model helps the rules:** 12 areas instead of 9 on the same pull requests. The rules alone were not better than any count of work in the area
- **A possible reason:** Lore ignores a short approval, and "took part most often" counts it. In this project a short approval may be a sign of an owner. GitHub also asks the listed owners for a review, so this method gets help from the list itself. This was not tested
- **Lore says little when it is not sure.** Two right decisions of two are too few to say how often it is right

### Limits
- One project, and 22 areas. A small difference cannot be seen
- A listed owner is not always the person who can explain the code best. Who can explain it was not measured
- Only teams of one person were tested, without tickets from a company, Slack or an ownership record
- Lore was not changed after the results. A change, such as counting approvals a little, must be tested on another project
