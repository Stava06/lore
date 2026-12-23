# Decisions

Each entry says what was decided and why. Newest last.

## 1. Start with a fictional company
Real company data is private and has no answer key. A fictional one lets us know when Lore is wrong. It is also tidier than real life, so good results here do not prove that Lore works in a real company.

## 2. Keep the answers away from Lore
The correct answers are in `company/`. Lore reads only `build/`, and a test checks that no answers reach it.

## 3. `git blame` is not enough
Removing a feature flag moved a line, so `git blame` named the person who removed the flag instead of the one who built the feature. After a later change that person disappeared from it completely. Lore reads the full history.

## 4. Never guess who someone is
A commit is linked to a person by the work email in HR, and otherwise by the author of its pull request. If neither works, the person stays unknown. Similar names are not enough. Each link stores how it was made.

## 5. Take little from HR
Only name, work email, role, current team, manager and whether the person is active. No reason for leaving and no future leaving date.

## 6. Lore decides ownership
Answering "not defined" hands the problem back to the person who asked. Lore decides, shows its evidence, and a correction from the team wins immediately. The decision never grants access.

## 7. MCP is the first interface
People ask from the assistant they already use, so there is no new screen to build. It also allows a fair comparison: the same assistant, with and without Lore.

## 8. The current state comes from the code, and "unknown" is an answer
Whether a service has moved to Keycloak is read from its latest commit, not from documents or tickets. If the file is missing or has an unexpected value, the result is "unknown". Treating it as "not moved" would be a guess.

## 9. Lore finds migrations by itself
The first version had the Keycloak rule inside the code. The second moved it to a settings file, but someone would have to keep that file up to date, and it would become as outdated as the ownership record. Now nobody maintains a list.

Lore notices when the same setting changes from the same old value to the same new value in several services. Two services are enough when the changes share a ticket. Without a shared ticket it takes three, because two teams may make the same change by chance. The name comes from the ticket. This is plain comparison, so it needs no AI.

These numbers are a starting point and have been tried only on the fictional company.

## 10. Rules first, AI only for what is left
Some involvement is clear from the change itself: it only removed lines, it added a new file, or it was part of a migration. A review with no detailed comment is only an approval. Ordinary code decides these and stores the reason. It never forces an answer: everything else is marked "unclear" and left for the AI.

In the fictional company the rules decide 14 of 20 cases, all correctly. The rules were written by someone who knew these cases, so this does not show how well they would work elsewhere.
