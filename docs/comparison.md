# Does Lore help?

The same assistant (Claude Opus 5.6, medium effort) answered the same 10 questions twice: once with the raw files and once with only the Lore tools. Every answer was a new conversation in a separate folder without the answer key. The replies are in [`evals/results`](../evals/results).

## Result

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

## Where the raw files did better
- **q04**: found a Slack message in which the manager suggests Identity. Lore does not read Slack
- **q05**: named who has Keycloak access, and noticed that three services still use legacy-auth. With Lore, the assistant said it had not found who has access, although Lore knows

## Why the difference is small
The whole company fits in one conversation. In the trial question the assistant simply printed every file. A real company does not fit, so this comparison does not test the situation Lore is meant for.

## Limits
- One run per question, and only 10 questions
- Lore was built by people who knew these questions
- The answers were graded by Claude, which also helped to build Lore. It knew which answer came from which setup
- With raw files, 1.6 commands per question on average were refused by the permission rules. This may have added time and tokens
- Lore's own preparation, including the local model, was done before the clock started

## Next
Repeat the comparison on a company too large to print in one go, with questions written before looking at what Lore answers. If there is still no clear difference, Lore is not justified.
