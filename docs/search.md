# Finding a change in other words

Someone writes "customers get an empty file", and the change is called "Fix empty file when a report has no rows". Until now Lore took the changes with the most words of the question, and every word counted the same.

**Now rare words count more, and "reports" is the same word as "report".** When no change has every word, Lore returns the closest few and says which words it did not find. An assistant can add other words for the same thing: "sign in" for "login".

## The result
In a real project, Lore got 118 questions that other people wrote. **The right change was one of the first five in 93 of them (79%). Before it was 62 (53%).**

| 118 questions, the final part | First | One of the first five | Only this method was right | Only Lore before was right | Chance |
|---|---|---|---|---|---|
| Lore before | 41 | 62 | | | |
| **Lore now** | **75** | **93** | 32 | 1 | below 0.0001 |
| Meaning, a second local model | 73 | 94 | 37 | 5 | below 0.0001 |
| Lore now and meaning | 79 | 98 | 37 | 1 | below 0.0001 |

**Where it is still weak.** In 28 questions the change has less than half of the words. Lore now finds 8 of them, and found 1 before. Comparing meaning finds 16. So the second model does help there. Lore does not use it, because it must read every change, needs another download, and was wrong for one single word: "login" led to the report export. If long questions in other words turn out to be common, this decision should change.

This is one project, and the titles of issues are more exact than what people ask in a chat.

```bash
uv run python sources/measure_search.py ggml-org/llama.cpp --into build-github-history --final
```

It needs the small model `nomic-embed-text` in Ollama, only for the comparison.

## Everyday questions in the chat
The chat also got 54 everyday questions about the invented company, with the words that a right answer needs. 24 of them were kept apart until the chat was improved.

| | Before | Now |
|---|---|---|
| 30 questions used to improve it | 25 | 30 |
| **24 questions kept apart, asked once** | **17** | **20** |

After that, the four that failed were fixed too, so those 24 are no longer a fair test. Claude wrote both the questions and the rules, and the company is small. Without the local model, rules alone answer 43 of the 54. Before, the page took no questions of your own about the invented company without the model.

```bash
uv run python company/ask_questions.py --final
```

## The rules of the test
**These rules were written and committed before anything was measured.** In the results, "Words" is called "Lore now".

**The question.** In a real project, [llama.cpp](https://github.com/ggml-org/llama.cpp), people open an issue in their own words. Later someone fixes it in a pull request. Lore gets only the title of the issue, without a label like "Bug:". Can it find the pull request, between 2,500?

**What is hidden.** Lore does not get the link between the two, or the text of the issue. An issue that was opened by the author of its fix is left out, because one person uses the same words twice. All methods search the same text: title and description. The code and the comments are not part of this test.

**The parts.** Issues with an even number are development. Issues with an odd number are the final part, measured once after the search is finished.

**What is counted**
1. The main number: is the right pull request one of the first five?
2. Is it the first?
3. The same, only for issues where the pull request has less than half of the words of the question

**Compared with**

| Method | How it searches |
|---|---|
| **Lore before** | The most words of the question, then the newest |
| Words | Rare words count more, and "reports" is "report" (BM25). No model |
| Meaning | A small local model, `nomic-embed-text`, compares meanings |
| Words and meaning | Both lists joined. A high place in both wins |

**Decided in development, before the final part.** Words alone found 84 of 108 in the first five, and Lore before found 56. Adding meaning gave 86. That is too little for a second model that must read every change, and with one word it was wrong: "login" led to the report export. So Lore compares words. An assistant can add other words itself, such as "authentication".

**What Lore will use.** The simplest method that is best in development. If meaning adds nothing to words, Lore gets no second model. A sign test below 0.05 in the final part is needed to say that it is better than before.
