# The large company

42 services, 52 people and 474 pull requests, all invented. It tests whether Lore helps when the information is too large to read whole.

| File | What it holds |
|---|---|
| `people.yaml` | People, their teams over time, and who left |
| `services.yaml` | Services, the responsible team, and what the record says |
| `stories.yaml` | The hand-written events that the questions ask about |
| `questions.yaml` | 16 questions with answers |
| `hard_questions.yaml` | 10 questions about the whole company, with answers and grading rules |
| `truth.py` | Works out those answers from the truth, without Lore |
| `generate.py` | Everyday work around the stories. The same seed gives the same company |
| `build_large.py` | Writes everything Lore may read to `build-large/` |

**The questions and answers were committed before Lore ran on this company.** Answers must not change after a run. If one turns out to be wrong, record it in the results instead.

Five questions are marked `expect_hard`, because Lore will probably fail on them as it is today.

Limits: the everyday work comes from templates, so it is more uniform than real work. The questions were written by Claude, which also helped to build Lore and knows how it works.
