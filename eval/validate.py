"""Validation for the reviewed academic evaluation question set."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

REFUSAL = "Not found in the provided sources"
REQUIRED_FIELDS = {
    "id",
    "question",
    "subject",
    "unit",
    "ground_truth_answer",
    "source_file",
    "page",
    "relevant_chunk_ids",
    "should_refuse",
    "reviewed",
    "split",
}


class EvaluationSetError(ValueError):
    """Raised when a question set is malformed or not ready for scoring."""


def validate_records(records: list[dict[str, Any]], *, require_complete: bool = True) -> None:
    """Validate schema, source labels, human review, and required coverage."""
    errors: list[str] = []
    ids: set[str] = set()
    refusals = 0
    splits: Counter[str] = Counter()
    for row_no, record in enumerate(records, start=1):
        prefix = f"line {row_no}"
        if not isinstance(record, dict):
            errors.append(f"{prefix}: expected a JSON object")
            continue
        missing = REQUIRED_FIELDS - record.keys()
        if missing:
            errors.append(f"{prefix}: missing fields {', '.join(sorted(missing))}")
            continue
        item_id = record["id"]
        if not isinstance(item_id, str) or not item_id.strip():
            errors.append(f"{prefix}: id must be a non-empty string")
        elif item_id in ids:
            errors.append(f"{prefix}: duplicate id {item_id!r}")
        else:
            ids.add(item_id)
        for field in ("question", "subject"):
            if not isinstance(record[field], str) or not record[field].strip():
                errors.append(f"{prefix}: {field} must be a non-empty string")
        if record["reviewed"] is not True:
            errors.append(f"{prefix}: reviewed must be true before evaluation")
        if not isinstance(record["split"], str) or record["split"] not in {"dev", "test"}:
            errors.append(f"{prefix}: split must be 'dev' or 'test'")
        else:
            splits[record["split"]] += 1
        if not isinstance(record["should_refuse"], bool):
            errors.append(f"{prefix}: should_refuse must be boolean")
            continue
        relevant_ids = record["relevant_chunk_ids"]
        if not isinstance(relevant_ids, list) or any(
            not isinstance(value, str) or not value.strip() for value in relevant_ids
        ):
            errors.append(f"{prefix}: relevant_chunk_ids must be a list of non-empty strings")
            continue
        if len(set(relevant_ids)) != len(relevant_ids):
            errors.append(f"{prefix}: relevant_chunk_ids must not contain duplicate IDs")
        if record["should_refuse"]:
            refusals += 1
            if record["ground_truth_answer"] != REFUSAL:
                errors.append(f"{prefix}: out-of-scope expected answer must be exactly {REFUSAL!r}")
            if any(record[field] is not None for field in ("unit", "source_file", "page")):
                errors.append(f"{prefix}: refusal rows must have null unit, source_file, and page")
            if relevant_ids:
                errors.append(f"{prefix}: refusal rows must have no relevant chunk IDs")
        else:
            if (
                not isinstance(record["ground_truth_answer"], str)
                or not record["ground_truth_answer"].strip()
            ):
                errors.append(f"{prefix}: in-scope ground_truth_answer must be non-empty")
            source_file = record["source_file"]
            if (
                not isinstance(source_file, str)
                or not source_file.strip()
                or "/" in source_file
                or "\\" in source_file
            ):
                errors.append(f"{prefix}: in-scope source_file must be a valid non-empty filename")
            if type(record["page"]) is not int or record["page"] < 1:
                errors.append(f"{prefix}: in-scope page must be a positive physical/logical page")
            if record["unit"] is not None and (
                type(record["unit"]) is not int or record["unit"] < 1
            ):
                errors.append(f"{prefix}: unit must be null or a positive integer")
            if not relevant_ids:
                errors.append(f"{prefix}: in-scope rows need at least one relevant_chunk_id")
    if require_complete:
        if len(records) < 100:
            errors.append(f"dataset needs at least 100 reviewed rows; found {len(records)}")
        if refusals < 15:
            errors.append(f"dataset needs at least 15 out-of-scope rows; found {refusals}")
        if not splits["dev"] or not splits["test"]:
            errors.append("dataset must contain both dev and test splits")
    if errors:
        raise EvaluationSetError("\n".join(errors))


def load_testset(path: Path, *, require_complete: bool = True) -> list[dict[str, Any]]:
    """Load JSONL and validate it before any evaluation is run."""
    records = []
    try:
        with path.open(encoding="utf-8") as stream:
            for line_no, line in enumerate(stream, start=1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise EvaluationSetError(f"line {line_no}: invalid JSON: {exc.msg}") from exc
                records.append(value)
    except OSError as exc:
        raise EvaluationSetError(f"cannot read {path}: {exc}") from exc
    validate_records(records, require_complete=require_complete)
    return records
