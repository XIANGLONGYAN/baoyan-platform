"""Shared conservative literal term matching. Similar topics are not synonyms."""
import re

from .importer import normalize


def contains_term(value: str, term: str) -> bool:
    value, term = normalize(value), normalize(term)
    if not term:
        return False
    # ASCII short forms must not match inside unrelated words.
    if term.isascii():
        return bool(re.search(r'(?<![a-z0-9])' + re.escape(term) + r'(?![a-z0-9])', value))
    return term in value
