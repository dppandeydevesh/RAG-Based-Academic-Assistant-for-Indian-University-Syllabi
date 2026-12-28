"""Conservative extraction and matching for previous-year exam questions."""

import math
import re

from app.retrieval.bm25 import DEFAULT_STOPWORDS

_QUESTION_HEADING_RE = re.compile(
    r"^(?:question|ques?|q)(?:\s*[.\-]\s*|\s*)\d+[a-z]?\b", re.IGNORECASE
)
# "Question 4 (3 Marks, CO1, BL U, KL C):" is exam bookkeeping, not question content.
_HEADING_PREFIX_RE = re.compile(
    _QUESTION_HEADING_RE.pattern + r"(?:\s*/[^(]{0,30})?[.:)\s]*(?:\([^)]*\bmarks?\b[^)]*\))?",
    re.IGNORECASE,
)
_MARKS_SCHEME_RE = re.compile(r"\bmarks?,\s*co\d", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_YEAR_RE = re.compile(r"(?:19|20)\d{2}")

# Words that ask for exam questions rather than naming a topic.
_EXAM_REQUEST_WORDS = frozenset(
    {"asked", "end", "exam", "examination", "mid", "paper", "previous", "pyq", "question"}
    | {"term", "year"}
)

# Scanned papers often lose their question numbers, leaving only the instruction word.
_INSTRUCTION_RE = re.compile(
    r"^(?:\(?(?:\d{1,2}|[a-z])\s*[.)|]\s*)?"
    r"(?:analy[sz]e|briefly|compare|compute|define|derive|describe|develop|differentiate|discuss"
    r"|distinguish|draw|enlist|explain|find|give|how|identify|illustrate|list|outline|show|state"
    r"|summari[sz]e|use|using|what|why|write)\b",
    re.IGNORECASE,
)
_SECTION_BREAK_RE = re.compile(r"^(?:or\b[\d\W]*$|section\b|attempt\s+al[il]\b)", re.IGNORECASE)
_SENTENCE_END = (".", "?", "!", ":")


def extract_question_blocks(text: str) -> list[str]:
    """Return verbatim text blocks beginning at explicit Question/Q-number headings."""
    blocks: list[str] = []
    current: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if _QUESTION_HEADING_RE.match(stripped):
            if current:
                blocks.append(" ".join(current))
            current = [stripped]
        elif current and not stripped:
            blocks.append(" ".join(current))
            current = []
        elif current:
            current.append(stripped)
    if current:
        blocks.append(" ".join(current))
    return [block for block in blocks if block]


def extract_pyq_questions(text: str) -> list[str]:
    """Return questions from a PYQ chunk, including scans without question numbers.

    A final block cut off by the chunk boundary is marked with an ellipsis so that
    it is not mistaken for the complete question.
    """
    blocks = extract_question_blocks(text)
    if not blocks and not _MARKS_SCHEME_RE.search(text):
        blocks = _extract_unnumbered_questions(text)
    if blocks:
        compact_text = " ".join(text.split())
        last = " ".join(blocks[-1].split())
        if compact_text.endswith(last) and not last.endswith((*_SENTENCE_END, ")")):
            blocks[-1] = f"{blocks[-1]} …"
    return blocks


def _extract_unnumbered_questions(text: str) -> list[str]:
    """Split on instruction words that start a new sentence at the start of a line."""
    blocks: list[str] = []
    current: list[str] = []
    at_boundary = True

    def flush() -> None:
        if current:
            blocks.append(" ".join(current))
            current.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            # OCR also inserts blank lines mid-sentence, so only a finished sentence ends here.
            if current and current[-1].endswith(_SENTENCE_END):
                flush()
            at_boundary = True
            continue
        if _SECTION_BREAK_RE.match(line):
            flush()
            at_boundary = True
            continue
        if at_boundary and _INSTRUCTION_RE.match(line):
            flush()
            current.append(line)
        elif current and re.search(r"[A-Za-z]{3}", line):
            current.append(line)
        at_boundary = line.endswith(_SENTENCE_END)
    flush()
    return blocks


def _stem(token: str) -> str:
    """Fold regular English plurals so 'user stories' matches 'user story'."""
    if len(token) > 4 and token.endswith("ies"):
        return f"{token[:-3]}y"
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def _words(text: str) -> list[str]:
    return [_stem(token) for token in _TOKEN_RE.findall(text.casefold())]


def question_matches_query(query: str, question: str, *, subject: str | None = None) -> bool:
    """Require meaningful topic overlap before surfacing a PYQ as related.

    A one-word topic must appear in the question. The course's own name (for example
    "management" in Industrial Management) is too broad to count as a topic by itself.
    """
    query_tokens = {
        _stem(token)
        for token in _TOKEN_RE.findall(query.casefold())
        if len(token) > 1 and token not in DEFAULT_STOPWORDS and not _YEAR_RE.fullmatch(token)
    } - _EXAM_REQUEST_WORDS
    if not query_tokens:
        return False

    question_words = _words(_HEADING_PREFIX_RE.sub("", question, count=1))
    overlap = query_tokens.intersection(question_words)
    if len(query_tokens) == 1:
        return bool(overlap) and not query_tokens.intersection(_words(subject or ""))
    if len(query_tokens) == 2:
        return len(overlap) == 2 and _closest_distance(question_words, query_tokens) <= 5
    return len(overlap) >= max(2, math.ceil(len(query_tokens) * 0.5))


def _closest_distance(words: list[str], pair: set[str]) -> float:
    """Return the smallest gap between occurrences of two different words."""
    closest = math.inf
    previous: tuple[int, str] | None = None
    for index, word in enumerate(words):
        if word not in pair:
            continue
        if previous is not None and previous[1] != word:
            closest = min(closest, index - previous[0])
        previous = (index, word)
    return closest
