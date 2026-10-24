"""Generate original synthetic PDF, scan, and DOCX fixtures for the local demo."""

from pathlib import Path

import pymupdf
from docx import Document

OUTPUT = Path(__file__).resolve().parent / "generated"
PAGES = [
    (
        "UNIT I: Relational data\n"
        "Topic: Keys\n"
        "SYNTHETIC G62 SAMPLE - NOT AN OFFICIAL UNIVERSITY DOCUMENT\n\n"
        "In the fictional CampusLab database, Student has the attributes\n"
        "student_id, name, and programme. Its primary key is student_id.\n"
        "Enrollment has student_id and course_id. Together they form its\n"
        "composite primary key. Enrollment.student_id refers to Student.\n\n"
        "Topic: Sample exercise\n"
        "List the primary key of Student and the composite key of Enrollment.\n"
        "Only the schema in this synthetic note is evidence for the exercise."
    ),
    (
        "UNIT II: Transactions\n"
        "Topic: Atomic operations\n"
        "SYNTHETIC G62 SAMPLE - NOT AN OFFICIAL UNIVERSITY DOCUMENT\n\n"
        "The fictional CampusLab seat reservation performs two writes:\n"
        "create an Enrollment row and decrease the available_seats value.\n"
        "The sample's rule is that both writes commit together. If either\n"
        "write fails, both writes are rolled back. This illustrates atomicity.\n\n"
        "Topic: Unsupported material\n"
        "This sample contains no examination dates, faculty contacts,\n"
        "official grading rules, or query-optimizer implementation details."
    ),
]


def main() -> None:
    """Write reproducible synthetic inputs; keep generated binaries out of Git."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as pdf:
        for number, text in enumerate(PAGES, 1):
            page = pdf.new_page()
            page.insert_text((48, 55), text, fontsize=11)
            page.insert_text((48, 800), f"Synthetic teaching fixture | Page {number}", fontsize=9)
        pdf.save(OUTPUT / "synthetic_dbms.pdf", no_new_id=True)
        image = pdf[0].get_pixmap(dpi=200).tobytes("png")
    with pymupdf.open() as scan:
        page = scan.new_page()
        page.insert_image(page.rect, stream=image)
        scan.save(OUTPUT / "synthetic_dbms_scan.pdf", no_new_id=True)
    word = Document()
    for number, text in enumerate(PAGES):
        if number:
            word.add_page_break()
        for line in text.splitlines():
            word.add_paragraph(line)
    word.save(OUTPUT / "synthetic_dbms.docx")
    print(f"Generated original synthetic PDF, image-only PDF, and DOCX in {OUTPUT}")


if __name__ == "__main__":
    main()
