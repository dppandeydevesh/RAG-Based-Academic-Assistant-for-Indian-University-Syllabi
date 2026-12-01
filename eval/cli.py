"""Command line for evaluation-set validation and recorded prediction scoring."""

import argparse
import csv
import hashlib
import json
import math
import sys
from itertools import product
from pathlib import Path

from eval.metrics import score_experiment
from eval.validate import EvaluationSetError, load_testset

ROOT = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate a reviewed JSONL question set")
    validate.add_argument("--input", type=Path, default=ROOT / "testset.jsonl")
    validate.add_argument("--allow-incomplete", action="store_true")
    score = commands.add_parser("score", help="score one recorded predictions JSONL file")
    score.add_argument("--questions", type=Path, default=ROOT / "testset.jsonl")
    score.add_argument("--predictions", type=Path, required=True)
    score.add_argument("--experiment", default="recorded")
    score.add_argument("--top-k", type=int, default=5)
    score.add_argument("--output", type=Path, default=ROOT / "results/metrics.csv")
    run = commands.add_parser(
        "run", help="score recorded runs and report missing matrix experiments"
    )
    run.add_argument("--questions", type=Path, default=ROOT / "testset.jsonl")
    run.add_argument("--predictions-dir", type=Path, default=ROOT / "predictions")
    run.add_argument("--results-dir", type=Path, default=ROOT / "results")
    run.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    try:
        if args.command == "validate":
            records = load_testset(args.input, require_complete=not args.allow_incomplete)
            print(f"Valid: {len(records)} reviewed questions from {args.input}")
            return 0
        if args.command == "run":
            return _run_recorded_matrix(args)
        questions = load_testset(args.questions)
        predictions = _read_jsonl(args.predictions)
        metrics = score_experiment(questions, predictions, top_k=args.top_k)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        row = {"experiment": args.experiment, **metrics}
        exists = args.output.exists()
        with args.output.open("a", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row))
            if not exists:
                writer.writeheader()
            writer.writerow(row)
        print(json.dumps(row, indent=2))
        return 0
    except (EvaluationSetError, OSError, ValueError) as exc:
        print(f"Evaluation blocked: {exc}", file=sys.stderr)
        return 2


def _read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{line_no}: invalid JSON: {exc.msg}") from exc
                if not isinstance(row, dict):
                    raise ValueError(f"{path}:{line_no}: prediction must be an object")
                rows.append(row)
    return rows


def _run_recorded_matrix(args: argparse.Namespace) -> int:
    questions = load_testset(args.questions)
    experiment_rows = []
    for config in _experiment_matrix():
        prediction_path = args.predictions_dir / f"{config['experiment']}.jsonl"
        splits = sorted({question["split"] for question in questions})
        if not prediction_path.exists():
            experiment_rows.extend(
                {**config, "split": split, "status": "not_run"} for split in splits
            )
            continue
        try:
            predictions = _read_jsonl(prediction_path)
            _validate_prediction_id_coverage(questions, predictions)
            metadata = _read_metadata(
                args.predictions_dir / f"{config['experiment']}.meta.json",
                config,
                question_set_sha256=hashlib.sha256(args.questions.read_bytes()).hexdigest(),
            )
            for split in splits:
                split_questions = [question for question in questions if question["split"] == split]
                split_ids = {question["id"] for question in split_questions}
                split_predictions = [row for row in predictions if row.get("id") in split_ids]
                metrics = score_experiment(split_questions, split_predictions, top_k=args.top_k)
                experiment_rows.append(
                    {**config, **metadata, **metrics, "split": split, "status": "scored"}
                )
        except (OSError, ValueError) as exc:
            experiment_rows.extend(
                {**config, "split": split, "status": "failed", "error": str(exc)}
                for split in splits
            )

    args.results_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.results_dir / "metrics.csv"
    fields = [
        "experiment",
        "split",
        "run_timestamp",
        "corpus_version",
        "question_set_sha256",
        "generation_model",
        "embedding_model",
        "cost_usd",
        "generation",
        "chunk_size_words",
        "embedding",
        "retrieval",
        "reranker",
        "status",
        "error",
        "question_count",
        "answerable_count",
        "refusal_count",
        f"precision_at_{args.top_k}",
        f"recall_at_{args.top_k}",
        "citation_accuracy",
        "refusal_accuracy",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(experiment_rows)
    scored_experiments = {
        row["experiment"]
        for row in experiment_rows
        if row["status"] == "scored"
        and all(
            other["status"] == "scored"
            for other in experiment_rows
            if other["experiment"] == row["experiment"]
        )
    }
    scored = len(scored_experiments)
    report_path = args.results_dir / "summary.md"
    incomplete = list(
        dict.fromkeys(row["experiment"] for row in experiment_rows if row["status"] != "scored")
    )
    incomplete_list = "\n".join(f"- `{experiment}`" for experiment in incomplete)
    report_path.write_text(
        "# Evaluation run status\n\n"
        f"Reviewed questions: {len(questions)}. "
        f"Experiments scored: {scored}/{len(_experiment_matrix())}; "
        f"split-metric rows: "
        f"{sum(row['status'] == 'scored' for row in experiment_rows)}/{len(experiment_rows)}.\n\n"
        "Rows marked `not_run` have no recorded prediction file; rows marked `failed` "
        "have invalid recorded outputs. Neither has metric values. "
        "This report makes no quality claim.\n\n"
        "## Missing or failed experiments\n\n"
        f"{incomplete_list if incomplete_list else '- None'}\n",
        encoding="utf-8",
    )
    print(
        f"Scored {scored}/{len(_experiment_matrix())} experiments; "
        f"wrote {csv_path} and {report_path}"
    )
    return 0 if scored == len(_experiment_matrix()) else 2


def _validate_prediction_id_coverage(questions: list[dict], predictions: list[dict]) -> None:
    """Reject missing, extra, or duplicate prediction IDs before split-level scoring."""
    expected_ids = {question["id"] for question in questions}
    seen_ids: set[str] = set()
    for idx, row in enumerate(predictions, start=1):
        pred_id = row.get("id")
        if not isinstance(pred_id, str) or not pred_id.strip():
            raise ValueError(f"prediction row {idx} missing valid non-empty string 'id'")
        if pred_id in seen_ids:
            raise ValueError(f"predictions contain duplicate id {pred_id!r}")
        seen_ids.add(pred_id)
    if seen_ids != expected_ids:
        missing = expected_ids - seen_ids
        extra = seen_ids - expected_ids
        raise ValueError(
            f"prediction ids differ from testset; missing={sorted(missing)}, extra={sorted(extra)}"
        )


def _read_metadata(path: Path, config: dict, *, question_set_sha256: str) -> dict:
    """Load provenance metadata and reject results detached from their inputs."""
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"missing or invalid run metadata {path}: {exc}") from exc
    if not isinstance(metadata, dict):
        raise ValueError(f"run metadata must be a JSON object: {path}")
    required = {
        "experiment",
        "run_timestamp",
        "corpus_version",
        "question_set_sha256",
        "generation_model",
        "embedding_model",
        "cost_usd",
    }
    missing = required - metadata.keys()
    if missing:
        raise ValueError(f"run metadata missing fields: {', '.join(sorted(missing))}")
    if metadata["experiment"] != config["experiment"]:
        raise ValueError("run metadata experiment does not match prediction filename")
    if metadata["question_set_sha256"] != question_set_sha256:
        raise ValueError("run metadata question_set_sha256 does not match the reviewed input file")
    expected_embedding = config["embedding"] or None
    allowed_embeddings = (
        {None, expected_embedding} if config["retrieval"] == "bm25" else {expected_embedding}
    )
    if metadata["embedding_model"] not in allowed_embeddings:
        raise ValueError("run metadata embedding_model does not match the experiment matrix")
    for field in ("run_timestamp", "corpus_version", "generation_model"):
        if not isinstance(metadata[field], str) or not metadata[field].strip():
            raise ValueError(f"run metadata {field} must be a non-empty string")
    embedding_model = metadata["embedding_model"]
    if embedding_model is not None and (
        not isinstance(embedding_model, str) or not embedding_model.strip()
    ):
        raise ValueError("run metadata embedding_model must be null or a non-empty string")
    cost = metadata["cost_usd"]
    if cost is not None and (
        isinstance(cost, bool)
        or not isinstance(cost, (int, float))
        or not math.isfinite(cost)
        or cost < 0
    ):
        raise ValueError("run metadata cost_usd must be null or a non-negative finite number")
    return {key: metadata[key] for key in required}


def _experiment_matrix() -> list[dict]:
    rows = [
        {
            "experiment": "baseline_plain_gemini",
            "generation": "plain_gemini",
            "chunk_size_words": "",
            "embedding": "",
            "retrieval": "none",
            "reranker": "off",
        }
    ]
    dimensions = product(
        (256, 512, 1024),
        ("gemini-embedding-001", "BAAI/bge-small-en-v1.5"),
        ("dense", "bm25", "hybrid_rrf"),
        ("off", "term_overlap"),
    )
    for chunk_size, embedding, retrieval, reranker in dimensions:
        embedding_id = "gemini" if embedding.startswith("gemini") else "bge"
        experiment = f"rag_cs{chunk_size}_{embedding_id}_{retrieval}_rerank{reranker}"
        rows.append(
            {
                "experiment": experiment,
                "generation": "rag_gemini",
                "chunk_size_words": chunk_size,
                "embedding": embedding,
                "retrieval": retrieval,
                "reranker": reranker,
            }
        )
    return rows


if __name__ == "__main__":
    raise SystemExit(main())
