# Who should I ask about these files?

Lore gets the names of some files, for example from a change that someone is working on, and names up to three people with the earlier changes that this comes from.

```bash
uv run lore ask reports-api/export.py
```

An AI assistant uses the tool `who_to_ask`.

## How it works
Every earlier pull request gives points to the people who took part in it:

**points = what they did × how close it was × how long ago**

| Part | Numbers |
|---|---|
| What they did | wrote it 1, commented on it 1.5, only approved it 1 |
| How close | the same file 1, the same folder 0.3, the same service 0.1, elsewhere 0.003 |
| How long ago | half after 30 days |

There is no model in this step, so it takes a moment and always gives the same answer. The local model still says *what* someone did, such as "fixed" or "designed".

**An approval counts here, and does not count as understanding.** To know whom to ask, it helps to see who usually looks at these files. `who_knows`, and the decision about the responsible team, still ignore plain approvals.

People who left are not suggested. If one of them knew the files best, the answer says so. People who said that they are no longer responsible come last.

## Is it right?
**Yes, more often than the Git history. In 927 changes that Lore had not seen, its first name was a real reviewer in 69%. With the Git history it was 43%.**

| 927 pull requests, the final part | First name was right | One of the first three | Only Lore was right | Only this method was right | Chance |
|---|---|---|---|---|---|
| **Lore** | **637 (69%)** | 824 (89%) | | | |
| Git history | 401 (43%) | 600 (65%) | 305 | 69 | below 0.0001 |
| Last to change the files | 213 (23%) | 403 (43%) | 471 | 47 | below 0.0001 |
| Lore before | 494 (53%) | 739 (80%) | 176 | 33 | below 0.0001 |
| Took part most often in the area | 542 (58%) | 786 (85%) | 118 | 23 | below 0.0001 |
| Took part most often in the files | 639 (69%) | 830 (90%) | 66 | 68 | 0.93 |
| Reviews most in the project | 268 (29%) | 536 (58%) | 422 | 53 | below 0.0001 |

When only a written comment counts as an answer (457 pull requests), the first name was right in 272 for Lore, 144 for the Git history, and 261 for the count in the files (chance 0.2).

**What this shows**
- Two things make the difference: knowing who *reviewed*, which Git does not store, and looking at the files instead of the whole service
- **The exact points matter little.** Counting everyone who took part, the closest files first, is as good. Lore's points are not better than that
- **Lore knows when it is sure.** When the first name is far ahead it was right in 139 of 178 (78%), otherwise in 498 of 749 (66%)
- The local model had no part in this result

**What this does not show**
- One project, where GitHub itself asks the listed owners for a review. Another project can be different
- Who reviewed is not always who could explain it best. It is what can be checked
- An AI assistant that may read all the reviews on GitHub could count them too. That was not compared
- In a company with few pull requests there is little to learn from

Development, which was used to choose the numbers, gave almost the same: 671 of 934 for Lore and 410 for the Git history.

To repeat it. The download takes about 10 minutes, and only reads from GitHub:

```bash
uv run python sources/measure_who_to_ask.py ggml-org/llama.cpp --prs 2500 --into build-github-history --final
```

The newest 2,500 pull requests change every day, so new runs give slightly other numbers.

**See it happen:** open the page, choose a real project, and open the tab "Look back". It shows one real change at a time, whom Lore would have named, and who really reviewed it.

## The rules of the test
**These rules were written and committed before the final part was measured.**

**The question.** Lore goes back in time in a real project, [llama.cpp](https://github.com/ggml-org/llama.cpp). For every pull request it sees only what was merged before, and says who to ask about the changed files. The answer key is who really reviewed that pull request.

**The parts.** The newest 2,500 merged pull requests, oldest first:

| Part | Use |
|---|---|
| First 20% | Only history to learn from |
| 20% to 60% | **The final part.** Measured once, after the numbers above are committed |
| Last 40% | Development. The numbers were chosen here |

The development part is newer than the final part because its last 500 pull requests had already been studied.

**What is counted.** Every pull request with at least one changed file and one reviewer who is not its author. The author is never a possible answer. Files that list owners are left out.
1. The main number: is the first name one of the reviewers?
2. Is one of the first three?
3. When Lore says that the first name is far ahead (at least twice the points of the second), is it right more often?
4. The first two again, when only people who wrote a comment of more than three words count as an answer

**Compared with**

| Method | How it orders people |
|---|---|
| **Git history** | Who wrote the most changes in the same files, then in the folder, the area and the project. This is what `git log` can show. **The main comparison** |
| Last to change the files | The same steps, newest first. Close to `git blame` |
| Lore before | Who wrote or commented most in the area |
| Took part most often in the area | The same, and approvals count too. The best method in the [earlier test](open-source.md) |
| Took part most often in the files | Counts everyone, the closest files first |
| Reviews most in the project | The same people for every change |

**Known before the final part:** in development, the method "took part most often in the files" was almost as good as Lore. The method "Git history" was much worse.

**When Lore is better than a method:** more right first names, and a sign test on the pull requests where only one of the two is right gives less than 0.05. Otherwise there is no proven difference. The result is written here also if Lore loses.
