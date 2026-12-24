"""CV anonymisation, applied before any LLM call.

Regexes handle structured identifiers; header heuristics and spaCy NER handle
names and places. NER is imperfect, so this REDUCES identifiability and does not
guarantee anonymity. `find_structured_pii` is a second gate: callers must refuse
to contact an LLM if it returns anything.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Iterable

from app.ingest.cv_parser import is_section_heading

EMAIL = re.compile(r"[\w.+'-]+\s?@\s?[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"(?:https?://|www\.)[^\s|,;)]+", re.I)
BARE_DOMAIN = re.compile(
    r"(?<![\w@.])(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|me|co|info|ai|app|edu|uk|pk|in|de)"
    r"(?:/[^\s|,;)]*)?(?![\w.])", re.I)
SOCIAL = re.compile(
    r"\b(?:linkedin|github|gitlab|twitter|instagram|facebook|telegram|skype|medium|"
    r"stack ?overflow|kaggle|leetcode|whatsapp)[ \t]*(?::[ \t]*|/)@?[\w./+-]*\w", re.I)
HANDLE = re.compile(r"(?<![\w@])@[A-Za-z_][\w.]{2,}")
LABELLED_PHONE = re.compile(
    r"\b(?:phone|mobile|tel|telephone|cell|contact(?: no\.?| number)?)[ \t]*[.:]?[ \t]*"
    r"\+?[\d(][\d ().\-]{5,}\d", re.I)
PHONE = re.compile(r"(?<![\w.])\+?\(?\d[\d ().\-]{7,}\d(?!\w)")
_YEAR = r"(?:19|20)\d{2}"
_MONTH = r"(?:0?[1-9]|1[0-2])"
YEARS_ONLY = re.compile(
    rf"^\W*(?:{_MONTH}[ .\-]+)?{_YEAR}(?:[ .\-]+(?:{_MONTH}[ .\-]+)?{_YEAR})*(?:[ .\-]+{_MONTH})?\W*$")
_DATE = (r"(?:\d{1,2}(?:st|nd|rd|th)?[ ./-]+(?:\d{1,2}|[A-Za-z]{3,9})[ ./,-]+\d{2,4}"
         r"|[A-Za-z]{3,9}[ .]+\d{1,2}(?:st|nd|rd|th)?,?[ ]+\d{4}|\d{4}-\d{2}-\d{2}|\d{4})")
DOB = re.compile(
    rf"\b(?:date of birth|birth ?date|d\.?o\.?b\.?|born(?: on| in)?)[ \t]*[:\-]?[ \t]*{_DATE}", re.I)
AGE = re.compile(r"\baged?[ \t]*[:\-]?[ \t]*\d{2}\b|\b\d{2}[ -]?years?[ -]old\b", re.I)
GENDER_LABEL = re.compile(r"\b(?:gender|sex|marital status|pronouns)[ \t]*[:\-][ \t]*[^\n|,;]+", re.I)
GENDER_WORD = re.compile(
    r"\b(?:he/him(?:/his)?|she/her(?:/hers)?|they/them(?:/theirs)?|he|she|him|his|hers?|"
    r"himself|herself|male|female)\b", re.I)
HONORIFIC = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Mx)\b\.?(?=[ \t]+[A-Z])")
ADDRESS_LABEL = re.compile(
    r"\b(?:(?:home|postal|current|permanent) )?address[ \t]*:[ \t]*(?!\[)[^\s][^\n]*", re.I)
STREET = re.compile(
    r"\b(?:(?:House|Flat|Apt|Apartment|Unit|Plot)[ \t]*(?:No\.?|#)?[ \t]*)?\d+[A-Za-z]?,?[ \t]+"
    r"(?:[A-Z][\w.'-]*[ \t]+){0,4}(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Drive|Dr|Boulevard|Blvd|"
    r"Court|Ct|Close|Crescent|Terrace|Block|Sector)\b[^\n|]*")
POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?[ ]\d[A-Z]{2}\b|\b[A-Z]{2}[ ]\d{5}(?:-\d{4})?\b")
NAME_LABEL = re.compile(r"^[ \t]*(?:(?:full|first|last|candidate) )?name[ \t]*:[ \t]*([^\n|,;]+)",
                        re.I | re.M)
TAG = re.compile(r"\[[A-Z_]+\]")

# A header line containing any of these is a job title or degree, not a name.
ROLE_WORDS = {
    "computer", "science", "engineering", "technology", "information", "bsc", "msc", "ms", "bs", "phd",
    "engineer", "developer", "manager", "analyst", "scientist", "designer", "architect",
    "consultant", "intern", "student", "curriculum", "vitae", "resume", "cv", "lead", "senior",
    "junior", "software", "data", "backend", "frontend", "university", "college", "synthetic",
    "stack", "web", "specialist", "administrator", "tester"}

NerFunction = Callable[[str], Iterable[tuple[str, str]]]  # text -> (entity text, label)


@dataclass
class AnonymisedText:
    text: str
    counts: dict[str, int] = field(default_factory=dict)


def spacy_ner(model: str) -> NerFunction:
    import spacy

    nlp = spacy.load(model, disable=["lemmatizer"])

    def run(text: str) -> list[tuple[str, str]]:
        return [(e.text, e.label_) for e in nlp(text).ents if e.label_ in {"PERSON", "GPE"}]

    return run


def _is_phone(candidate: str) -> bool:
    return 9 <= sum(c.isdigit() for c in candidate) <= 15 and not YEARS_ONLY.match(candidate)


def _all_skill_words(value: str, protected: set[str] | frozenset[str]) -> bool:
    """True only if EVERY word belongs to a skill name. "Django REST" is a skill phrase,
    but "Ruby Chen" and "Candidate C" are names that merely contain a skill word."""
    vocabulary = {word for term in protected for word in term.split()}
    return all(word.lower().strip(".,") in vocabulary for word in value.split())


def _header_name(lines: list[str], protected: set[str]) -> str | None:
    """The first header line that looks like a personal name, if there is one."""
    seen = 0
    for line in lines:
        line = re.sub(r"\([^)]*\)", "", line).split("|")[0].strip(" ,#")
        if not line:
            continue
        seen += 1
        if seen > 5 or is_section_heading(line):
            return None
        words = line.split()
        if (2 <= len(words) <= 4 and not re.search(r"[\d\[\]@:/]", line)
                and all(w[0].isupper() for w in words)
                and not any(w.lower().strip(".") in ROLE_WORDS for w in words)
                and not _all_skill_words(line, protected)):
            return line
    return None


def anonymise(text: str, ner: NerFunction | None = None,
              protected_terms: set[str] | frozenset[str] = frozenset(),
              known_names: Iterable[str] = ()) -> AnonymisedText:
    """Replace identifiers with tags such as [NAME]. Pure, given `ner`.

    protected_terms: lower-case skill names that must never be redacted ("java", "socket.io").
    known_names: names supplied by the candidate, scrubbed by exact match.
    """
    counts: dict[str, int] = {}

    def replace(pattern: re.Pattern, tag: str, source: str, accept=lambda s: True) -> str:
        def substitute(match: re.Match) -> str:
            if not accept(match.group()):
                return match.group()
            counts[tag] = counts.get(tag, 0) + 1
            return f"[{tag}]"
        return pattern.sub(substitute, source)

    def not_skill(value: str) -> bool:
        return value.lower() not in protected_terms

    names = [n.strip() for n in known_names if n.strip()]
    labelled = NAME_LABEL.search(text)
    if labelled:
        names.append(labelled.group(1).strip())

    text = replace(EMAIL, "EMAIL", text)
    text = replace(URL, "URL", text)
    text = replace(BARE_DOMAIN, "URL", text, not_skill)
    text = replace(SOCIAL, "URL", text)
    text = replace(HANDLE, "URL", text)
    text = replace(DOB, "DOB", text)
    text = replace(AGE, "AGE", text)
    text = replace(ADDRESS_LABEL, "ADDRESS", text)
    text = replace(STREET, "ADDRESS", text)
    text = replace(POSTCODE, "ADDRESS", text)
    text = replace(LABELLED_PHONE, "PHONE", text)
    text = replace(PHONE, "PHONE", text, _is_phone)
    text = replace(GENDER_LABEL, "GENDER", text)
    text = replace(HONORIFIC, "GENDER", text)
    text = replace(GENDER_WORD, "GENDER", text)

    header = _header_name(text.splitlines(), protected_terms)
    if header:
        names.append(header)

    places: list[str] = []
    for value, label in (ner(text) if ner else ()):
        for piece in value.split("\n"):
            piece = TAG.sub("", piece).strip(" ,.;:|-#*")
            if len(piece) < 2 or is_section_heading(piece):
                continue
            if _all_skill_words(piece, protected_terms):
                continue
            (names if label == "PERSON" else places).append(piece)

    def scrub(values: list[str], tag: str, split_words: bool) -> None:
        nonlocal text
        targets = set(values)
        if split_words:
            targets |= {word for value in values for word in (w.strip(".,()") for w in value.split())
                        if len(word) >= 3 and word[0].isupper() and word.lower() not in ROLE_WORDS}
        for target in sorted(targets, key=lambda t: (-len(t), t)):
            if target.lower() in protected_terms:
                continue
            for form in dict.fromkeys((target, target.upper())):
                text = replace(re.compile(rf"(?<![\w\[]){re.escape(form)}(?![\w\]])"), tag, text)

    scrub(names, "NAME", split_words=True)
    scrub(places, "LOCATION", split_words=False)
    return AnonymisedText(text, counts)


def hide_words(text: str, words: Iterable[str]) -> tuple[str, int]:
    """Replace whole words or phrases the candidate chose, ignoring case, with [HIDDEN].

    Unlike `anonymise` this honours the request even for skill names.
    The review page previews the same rule (frontend/src/lib/redaction.ts).
    """
    total = 0
    for word in sorted({w.strip() for w in words if w.strip()}, key=lambda w: (-len(w), w)):
        text, count = re.subn(rf"(?<!\w){re.escape(word)}(?!\w)", "[HIDDEN]", text, flags=re.I)
        total += count
    return text, total


def find_structured_pii(text: str,
                        protected_terms: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """Kinds of identifier still present. Returns kinds, not values, so it is safe to log."""
    text = TAG.sub(" ", text)
    kinds = {kind for kind, pattern in (
        ("email", EMAIL), ("url", URL), ("dob", DOB), ("age", AGE), ("phone", LABELLED_PHONE))
        if pattern.search(text)}
    if any(_is_phone(m.group()) for m in PHONE.finditer(text)):
        kinds.add("phone")
    if any(m.group().lower() not in protected_terms for m in BARE_DOMAIN.finditer(text)):
        kinds.add("url")
    return sorted(kinds)
