# Does Lore help?

**Not yet. On the large company, the same assistant gave better answers without Lore.**

The same assistant (Claude Opus 5.6, medium effort) answered the same questions twice: once with the raw files and once with only the Lore tools. Every answer was a new conversation in a separate folder without the answer key.

## The large company: 16 questions written in advance

42 services and 474 pull requests. The replies are in [`evals/results-large`](../evals/results-large).

| | Raw files | Lore |
|---|---|---|
| Correct | **16 of 16** | 11 of 16 |
| Debatable | 0 | 1 |
| Wrong or not found | 0 | 4 |
| Average time | 19.9 s | **8.2 s** |
| Average input tokens | 87,536 | **20,889** |
| Average tool calls | 10.4 | 4.6 |

Preparing Lore took another 16 minutes with the local model, once. That is not in the table.

### What Lore got wrong
All five were marked `expect_hard` before the run.

| Question | What happened | Why |
|---|---|---|
| b04 | Could not say that the page is out of date | Lore checks documents only against migrations of several services |
| b05 (debatable) | "Most likely Checkout, but this isn't settled" | Old work counts like new work, and Slack is not read |
| b07 | Sent the customer's problem to the wrong person | Search is by key words, and the pull request uses other words |
| b08 | **Said the reason was not recorded, but it was** | The reason is in a review comment, which Lore does not return |
| b10 | **Said the reason was not recorded, but it was** | The reason is in Slack, which Lore does not read |

b08 and b10 are the worst kind of mistake. Lore says "not recorded" when it should say "not in the places I looked".

In b13 both named the right person, but only the raw files showed that someone who left is still on the access list. Lore hides this.

### What this means
- An assistant that can search every source freely is very good. Lore gives it less information, already filtered
- The idea that Lore helps once the company is too large to read whole was **wrong at this size**. The assistant searches instead of reading everything
- Lore's proven advantage is speed and tokens, not correctness

### What was not tested
- The raw files were all in one folder, clean and open to everyone. Real sources are separate systems with separate permissions
- One run per question
- Claude graded the answers, knew which was which, and helped to build Lore

## The small company: 10 questions known in advance

The replies are in [`evals/results`](../evals/results).

| | Raw files | Lore |
|---|---|---|
| Clearly correct | 8 of 10 | 10 of 10 |
| Debatable | 2 | 0 |
| Clearly wrong | 0 | 0 |
| Average time | 13.4 s | 7.9 s |
| Average input tokens | 40,958 | 9,492 |
| Average tool calls | 7.0 | 2.8 |

**On this small company, Lore does not show a clear advantage in correctness.** It used about a quarter of the input tokens and was faster.

The two debatable answers from the raw files:
- **q02**: suggested Ron as a backup for Keycloak, while saying his approval proves little. The answer key says not to suggest him
- **q04**: said that no team officially owns organizations-api, and that Identity is the best team to ask

### Where the raw files did better
- **q04**: found a Slack message in which the manager suggests Identity. Lore does not read Slack
- **q05**: named who has Keycloak access, and noticed that three services still use legacy-auth. With Lore, the assistant said it had not found who has access, although Lore knows

### Why the difference is small
The whole company fits in one conversation. In the trial question the assistant simply printed every file. A real company does not fit, so this comparison does not test the situation Lore is meant for.

### Limits
- One run per question, and only 10 questions
- Lore was built by people who knew these questions
- The answers were graded by Claude, which also helped to build Lore. It knew which answer came from which setup
- With raw files, 1.6 commands per question on average were refused by the permission rules. This may have added time and tokens
- Lore's own preparation, including the local model, was done before the clock started
