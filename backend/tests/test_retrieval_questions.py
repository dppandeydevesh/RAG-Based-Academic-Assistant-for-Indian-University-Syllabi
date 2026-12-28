"""Tests for extracting and conservatively matching explicit exam questions."""

import pytest
from app.retrieval.questions import (
    extract_pyq_questions,
    extract_question_blocks,
    question_matches_query,
)


def test_extract_question_blocks_splits_adjacent_questions():
    text = (
        "Module header\n"
        "Question 6: Explain backpropagation in neural networks.\n"
        "Question 7: Implement OR using a McCulloch-Pitts neuron."
    )

    assert extract_question_blocks(text) == [
        "Question 6: Explain backpropagation in neural networks.",
        "Question 7: Implement OR using a McCulloch-Pitts neuron.",
    ]


def test_question_matching_keeps_topic_related_neuron_question():
    assert question_matches_query(
        "McCulloch Pitts neuron",
        "Question 7: Implement OR using a McCulloch-Pitts neuron.",
    )


def test_question_matching_rejects_vague_single_term_query():
    assert not question_matches_query(
        "management",
        "Question 5: Explain financial management meaning and objectives.",
        subject="Industrial Management",
    )


def test_question_matching_rejects_widely_separated_generic_terms():
    assert not question_matches_query(
        "meaning of management",
        "Question 5: Explain the meaning, objectives, and key functions of Financial Management.",
    )


def test_question_matching_keeps_exact_two_term_topic():
    assert question_matches_query(
        "Affine Cipher",
        "Question 2: Explain how an affine cipher encrypts a message.",
    )


@pytest.mark.parametrize(
    ("query", "question", "subject"),
    [
        (
            "What is backpropagation?",
            "Question 3 (4 Marks, CO2, BL A, KL C): Explain Backpropagation learning algorithm.",
            "Soft Computing",
        ),
        (
            "Explain sprint backlog",
            "Question 2: Explain the evolution of the Sprint Backlog in detail and discuss "
            "how it relates to the Product Backlog.",
            "Agile Software Development",
        ),
        (
            "What is a user story?",
            "Question 5: The product owner proposes several user stories for the release.",
            "Agile Software Development",
        ),
        (
            "What questions were asked in the 2024 end term exam on RSA?",
            "Compute the ciphertext for the given plaintext using RSA encryption.",
            "Cryptography",
        ),
    ],
)
def test_question_matching_accepts_real_topic_queries(query, question, subject):
    assert question_matches_query(query, question, subject=subject)


@pytest.mark.parametrize(
    "query", ["marks", "What is Agile?", "previous year question paper", "What is Kanban?"]
)
def test_question_matching_rejects_boilerplate_course_name_and_absent_topics(query):
    question = "Question 7 / Section C Q1 (10 Marks, CO2, BL A): Explain Scrum in Agile teams."

    assert not question_matches_query(query, question, subject="Agile Software Development")


@pytest.mark.parametrize("heading", ["Q.1", "Q 1", "Q1a", "Que 1", "Question-1", "Question 1:"])
def test_extract_question_blocks_accepts_common_heading_styles(heading):
    text = f"Section A\n{heading} Explain DES."

    assert extract_question_blocks(text) == [f"{heading} Explain DES."]


def test_extract_pyq_questions_splits_scanned_paper_without_numbers():
    # Layout taken from the OCR text of a Cryptography end-term paper.
    text = (
        "Section -B\nAttempt Ali Questions 6 X 6 = 36 Marks\n\n"
        "Discuss how one can achieve privacy and\nauthentication in PGP. Explain the purpose of "
        "Owner\n\nTrust field maintained in the Public key ring of PGP.\n"
        "Briefly discuss the motivation of Kerberos scheme.\n"
        "OR 6 3\n"
        "Describe the structure of DES, including its key"
    )

    assert extract_pyq_questions(text) == [
        "Discuss how one can achieve privacy and authentication in PGP. Explain the purpose of "
        "Owner Trust field maintained in the Public key ring of PGP.",
        "Briefly discuss the motivation of Kerberos scheme.",
        "Describe the structure of DES, including its key …",
    ]


def test_extract_pyq_questions_marks_only_blocks_cut_by_the_chunk_boundary():
    assert extract_pyq_questions("Question 1: Define AES.\n\nQuestion 2: For set A, muA(") == [
        "Question 1: Define AES.",
        "Question 2: For set A, muA( …",
    ]
    assert extract_pyq_questions("Question 1: List the primes\n\nPage 1") == [
        "Question 1: List the primes"
    ]


def test_extract_pyq_questions_ignores_tail_of_a_numbered_question():
    # The heading of this question sits in the previous overlapping chunk.
    assert extract_pyq_questions("3 Marks, CO4, BL A, KL P):\nFind the core of A.") == []
