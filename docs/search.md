# Finding a change in other words

Someone asks about "login", and the change says "sign in with Keycloak". Until now Lore compared words, so it found nothing.

## The rules of the test
**These rules were written and committed before anything was measured.**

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
