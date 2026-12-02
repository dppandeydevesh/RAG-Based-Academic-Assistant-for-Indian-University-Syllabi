"""Metric calculations over reviewed labels and recorded predictions."""

from collections.abc import Iterable
from typing import Any


def score_experiment(
    questions: list[dict[str, Any]],
    predictions: list[dict[str, Any]],
    *,
    top_k: int = 5,
) -> dict[str, float | int | str | None]:
    """Compute retrieval, citation, and refusal metrics without judge-generated scores."""
    if top_k < 1:
        raise ValueError("top_k must be positive")
    by_id: dict[str, dict[str, Any]] = {}
    for idx, row in enumerate(predictions, start=1):
        pred_id = row.get("id")
        if not isinstance(pred_id, str) or not pred_id.strip():
            raise ValueError(f"prediction row {idx} missing valid non-empty string 'id'")
        if pred_id in by_id:
            raise ValueError(f"predictions contain duplicate id {pred_id!r}")
        by_id[pred_id] = row

    expected_ids = {row["id"] for row in questions}
    if set(by_id) != expected_ids:
        missing = expected_ids - by_id.keys()
        extra = by_id.keys() - expected_ids
        raise ValueError(
            f"prediction ids differ from testset; missing={sorted(missing)}, extra={sorted(extra)}"
        )

    precision_values: list[float] = []
    recall_values: list[float] = []
    citation_values: list[float] = []
    refusal_correct = 0
    for question in questions:
        prediction = by_id[question["id"]]
        retrieved = _string_list(prediction.get("retrieved_chunk_ids", []), "retrieved_chunk_ids")[
            :top_k
        ]
        cited_chunk_ids = _string_list(prediction.get("cited_chunk_ids", []), "cited_chunk_ids")
        relevant = set(question["relevant_chunk_ids"])
        if not isinstance(prediction.get("refused"), bool):
            raise ValueError(f"prediction {question['id']!r} needs a boolean refused field")
        if not isinstance(prediction.get("answer"), str):
            raise ValueError(f"prediction {question['id']!r} needs an answer string")
        if not isinstance(prediction.get("citations", []), list):
            raise ValueError(f"prediction {question['id']!r} citations must be a list")
        if not question["should_refuse"]:
            overlap = relevant.intersection(retrieved)
            precision_values.append(len(overlap) / min(top_k, len(retrieved)) if retrieved else 0.0)
            recall_values.append(len(overlap) / len(relevant))
            citation_values.append(
                float(_citation_matches(question, prediction, cited_chunk_ids, relevant))
            )
        is_correct_refusal = prediction["refused"] == question["should_refuse"]
        if question["should_refuse"]:
            is_correct_refusal = (
                is_correct_refusal
                and prediction["answer"] == question["ground_truth_answer"]
                and not prediction["citations"]
                and not cited_chunk_ids
            )
        refusal_correct += int(is_correct_refusal)

    return {
        "question_count": len(questions),
        "answerable_count": len(precision_values),
        "refusal_count": len(questions) - len(precision_values),
        f"precision_at_{top_k}": _mean_or_none(precision_values),
        f"recall_at_{top_k}": _mean_or_none(recall_values),
        "citation_accuracy": _mean_or_none(citation_values),
        "refusal_accuracy": refusal_correct / len(questions) if questions else None,
    }


def _citation_matches(
    question: dict[str, Any],
    prediction: dict[str, Any],
    cited_chunk_ids: list[str],
    relevant_chunk_ids: set[str],
) -> bool:
    citations = prediction.get("citations", [])
    if not isinstance(citations, list):
        raise ValueError("citations must be a list")
    if not cited_chunk_ids:
        return False
    if relevant_chunk_ids and not relevant_chunk_ids.intersection(cited_chunk_ids):
        return False
    return bool(citations) and all(
        isinstance(citation, dict)
        and citation.get("source_file") == question["source_file"]
        and type(citation.get("page")) is int
        and citation.get("page") == question["page"]
        for citation in citations
    )


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ValueError(f"{field} must be a list of non-empty strings")
    return value


def _mean_or_none(values: Iterable[float]) -> float | None:
    values = list(values)
    return sum(values) / len(values) if values else None
