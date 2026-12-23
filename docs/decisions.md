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

## 9. Topics are settings, not code
The first version had the Keycloak rule written inside the program, so every new topic needed a code change. Topics now live in `topics.yaml`, and the code only knows how to apply a rule. This came up in the review of the first pull request.
