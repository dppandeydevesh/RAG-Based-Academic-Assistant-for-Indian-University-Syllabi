"""Tests for the reviewed question-set contract and deterministic metrics."""

import hashlib
import json
from argparse import Namespace

import pytest

from eval.cli import _experiment_matrix, _run_recorded_matrix
from eval.metrics import score_experiment
from eval.validate import REFUSAL, EvaluationSetError, validate_records


def _question(*, should_refuse: bool = False) -> dict:
    return {
        "id": "q1-out" if should_refuse else "q1",
        "question": "What does the source state?",
        "subject": "Example subject",
        "unit": None if should_refuse else 1,
        "ground_truth_answer": REFUSAL if should_refuse else "The source answer.",
        "source_file": None if should_refuse else "notes.pdf",
        "page": None if should_refuse else 2,
        "relevant_chunk_ids": [] if should_refuse else ["chunk-1", "chunk-2"],
        "should_refuse": should_refuse,
        "reviewed": True,
        "split": "test",
    }


def test_reviewed_in_scope_and_refusal_rows_validate():
    validate_records([_question(), _question(should_refuse=True)], require_complete=False)


def test_unreviewed_question_is_rejected():
    row = _question()
    row["reviewed"] = False
    with pytest.raises(EvaluationSetError, match="reviewed must be true"):
        validate_records([row], require_complete=False)


def test_refusal_requires_exact_text_and_no_source_labels():
    row = _question(should_refuse=True)
    row["ground_truth_answer"] = "Probably not in the notes"
    with pytest.raises(EvaluationSetError, match="must be exactly"):
        validate_records([row], require_complete=False)


def test_score_experiment_calculates_retrieval_citation_and_refusal_metrics():
    questions = [_question(), _question(should_refuse=True)]
    predictions = [
        {
            "id": "q1",
            "retrieved_chunk_ids": ["chunk-1", "other"],
            "cited_chunk_ids": ["chunk-1"],
            "citations": [{"source_file": "notes.pdf", "page": 2}],
            "refused": False,
        },
        {
            "id": "q1-out",
            "retrieved_chunk_ids": [],
            "cited_chunk_ids": [],
            "citations": [],
            "refused": True,
            "answer": REFUSAL,
        },
    ]
    predictions[0]["answer"] = "The source answer."
    results = score_experiment(questions, predictions, top_k=2)
    assert results == {
        "question_count": 2,
        "answerable_count": 1,
        "refusal_count": 1,
        "precision_at_2": 0.5,
        "recall_at_2": 0.5,
        "citation_accuracy": 1.0,
        "refusal_accuracy": 1.0,
    }


def test_score_requires_prediction_ids_to_match_testset():
    with pytest.raises(ValueError, match="prediction ids differ"):
        score_experiment([_question()], [], top_k=5)


def test_planned_matrix_contains_one_baseline_and_36_rag_configurations():
    experiments = _experiment_matrix()
    assert len(experiments) == 37
    assert len({row["experiment"] for row in experiments}) == 37
    assert experiments[0]["experiment"] == "baseline_plain_gemini"


def test_run_writes_scored_and_not_run_rows_without_fabricating_metrics(tmp_path):
    questions = []
    predictions = []
    for index in range(100):
        refusal = index >= 85
        question = _question(should_refuse=refusal)
        question.update(
            {
                "id": f"q{index}",
                "split": "dev" if index < 70 else "test",
            }
        )
        questions.append(question)
        predictions.append(
            {
                "id": question["id"],
                "answer": REFUSAL if refusal else "The source answer.",
                "refused": refusal,
                "retrieved_chunk_ids": [] if refusal else ["chunk-1"],
                "cited_chunk_ids": [] if refusal else ["chunk-1"],
                "citations": [] if refusal else [{"source_file": "notes.pdf", "page": 2}],
            }
        )

    question_path = tmp_path / "testset.jsonl"
    question_text = "\n".join(json.dumps(row) for row in questions)
    question_path.write_text(question_text, encoding="utf-8")
    prediction_dir = tmp_path / "predictions"
    prediction_dir.mkdir()
    (prediction_dir / "baseline_plain_gemini.jsonl").write_text(
        "\n".join(json.dumps(row) for row in predictions), encoding="utf-8"
    )
    metadata = {
        "experiment": "baseline_plain_gemini",
        "run_timestamp": "2026-11-27T00:00:00Z",
        "corpus_version": "fixture-corpus",
        "question_set_sha256": hashlib.sha256(question_text.encode()).hexdigest(),
        "generation_model": "fixture-model",
        "embedding_model": None,
        "cost_usd": 0.0,
    }
    (prediction_dir / "baseline_plain_gemini.meta.json").write_text(
        json.dumps(metadata), encoding="utf-8"
    )
    results_dir = tmp_path / "results"

    code = _run_recorded_matrix(
        Namespace(
            questions=question_path,
            predictions_dir=prediction_dir,
            results_dir=results_dir,
            top_k=5,
        )
    )

    rows = (results_dir / "metrics.csv").read_text(encoding="utf-8").splitlines()
    summary = (results_dir / "summary.md").read_text(encoding="utf-8")
    assert code == 2
    assert len(rows) == 75
    assert ",not_run," in rows[3]
    assert "Experiments scored: 1/37" in summary
    assert summary.count("rag_cs256_bge_bm25_rerankoff") == 1
    assert "makes no quality claim" in summary


def test_score_experiment_validates_id_boolean_page_and_empty_answerable_split():
    with pytest.raises(ValueError, match="valid non-empty string 'id'"):
        score_experiment([_question()], [{"retrieved_chunk_ids": []}], top_k=5)

    q_answerable = _question(should_refuse=False)
    bad_page_pred = [
        {
            "id": "q1",
            "retrieved_chunk_ids": ["chunk-1"],
            "cited_chunk_ids": ["chunk-1"],
            "citations": [{"source_file": "notes.pdf", "page": True}],
            "refused": False,
            "answer": "Answer",
        }
    ]
    res = score_experiment([q_answerable], bad_page_pred, top_k=5)
    assert res["citation_accuracy"] == 0.0

    # Pure refusal split must not fabricate 0.0 precision/recall/citation accuracy
    refusal_only = score_experiment(
        [_question(should_refuse=True)],
        [
            {
                "id": "q1-out",
                "retrieved_chunk_ids": [],
                "cited_chunk_ids": [],
                "citations": [],
                "refused": True,
                "answer": REFUSAL,
            }
        ],
        top_k=5,
    )
    assert refusal_only["precision_at_5"] is None
    assert refusal_only["recall_at_5"] is None
    assert refusal_only["citation_accuracy"] is None
    assert refusal_only["refusal_accuracy"] == 1.0


def test_run_matrix_rejects_extra_ids_and_accepts_null_embed_for_bm25(tmp_path):
    questions = []
    predictions = []
    for index in range(100):
        refusal = index >= 85
        q = _question(should_refuse=refusal)
        q.update({"id": f"q{index}", "split": "dev" if index < 70 else "test"})
        questions.append(q)
        predictions.append(
            {
                "id": q["id"],
                "answer": REFUSAL if refusal else "The source answer.",
                "refused": refusal,
                "retrieved_chunk_ids": [] if refusal else ["chunk-1"],
                "cited_chunk_ids": [] if refusal else ["chunk-1"],
                "citations": [] if refusal else [{"source_file": "notes.pdf", "page": 2}],
            }
        )

    question_path = tmp_path / "testset.jsonl"
    question_text = "\n".join(json.dumps(r) for r in questions)
    question_path.write_text(question_text, encoding="utf-8")
    pred_dir = tmp_path / "preds"
    pred_dir.mkdir()
    exp_name = "rag_cs256_gemini_bm25_rerankoff"
    (pred_dir / f"{exp_name}.jsonl").write_text(
        "\n".join(json.dumps(r) for r in predictions), encoding="utf-8"
    )
    (pred_dir / f"{exp_name}.meta.json").write_text(
        json.dumps(
            {
                "experiment": exp_name,
                "run_timestamp": "2026-12-01T00:00:00Z",
                "corpus_version": "c1",
                "question_set_sha256": hashlib.sha256(question_text.encode()).hexdigest(),
                "generation_model": "gemini-3.8-flash",
                "embedding_model": None,
                "cost_usd": 0.0,
            }
        ),
        encoding="utf-8",
    )
    results_dir = tmp_path / "results"
    _run_recorded_matrix(
        Namespace(
            questions=question_path,
            predictions_dir=pred_dir,
            results_dir=results_dir,
            top_k=5,
        )
    )
    summary = (results_dir / "summary.md").read_text(encoding="utf-8")
    assert "Experiments scored: 1/37" in summary

    # Adding an unknown prediction ID must fail validation rather than silently scoring
    (pred_dir / f"{exp_name}.jsonl").write_text(
        "\n".join(json.dumps(r) for r in [*predictions, {"id": "bogus"}]),
        encoding="utf-8",
    )
    results_bad = tmp_path / "results_bad"
    _run_recorded_matrix(
        Namespace(
            questions=question_path,
            predictions_dir=pred_dir,
            results_dir=results_bad,
            top_k=5,
        )
    )
    assert "Experiments scored: 0/37" in (results_bad / "summary.md").read_text(encoding="utf-8")
