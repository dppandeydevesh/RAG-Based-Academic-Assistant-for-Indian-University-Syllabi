"""Conservative normalization that retains line boundaries for heading detection."""

import re
import unicodedata


def clean_text(text: str) -> str:
    """Normalize Unicode/spacing without deleting equations, case, or line-end hyphens."""
    # NFC preserves superscripts/math symbols that NFKC can change semantically.
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(
        char for char in text if char in "\n\t" or unicodedata.category(char) not in {"Cc", "Cf"}
    )
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
