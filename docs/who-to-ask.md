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

## Is it right? The rules of the test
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
