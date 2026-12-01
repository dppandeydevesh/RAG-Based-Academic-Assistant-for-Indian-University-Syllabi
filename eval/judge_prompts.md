# Optional LLM judge prompts

Use these only after retrieval, citation, and refusal metrics have been computed
from reviewed labels. Keep each question in the same development/test split as its
answer. Record judge provider, exact model version, date, prompt version, token
usage, and estimated cost. Do not use judge scores as ground truth or as a reason
to omit human review.

## Faithfulness

```text
You are grading faithfulness. Treat the supplied passages as the only evidence.
Compare the answer with the passages. Give an integer score from 1 to 5, where 1
means the answer is mostly unsupported or contradicted and 5 means every material
claim is supported. Do not reward fluency or outside knowledge. Return JSON with
score, unsupported_claims, and a short rationale.

Question: {{question}}
Passages: {{passages}}
Answer: {{answer}}
```

## Relevance

```text
You are grading whether the answer responds to the question using the supplied
course material. Give an integer score from 1 to 5, where 1 means unrelated and 5
means directly answers all requested parts. Do not add facts. Return JSON with
score and a short rationale.

Question: {{question}}
Expected answer: {{ground_truth_answer}}
Generated answer: {{answer}}
```

Human reviewers must inspect judge disagreements and all draft questions before
the held-out test split is used.
