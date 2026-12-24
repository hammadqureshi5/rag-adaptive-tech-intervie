import io

import docx
import pytest

from app.core.logging import EventLog
from app.core.settings import ROOT
from app.ingest.anonymiser import anonymise, find_structured_pii, hide_words
from app.ingest.cv_extract import PIIDetectedError, extract_cv
from app.ingest.cv_parser import CVParseError, parse_cv
from app.ingest.jd_extract import extract_jd, seniority_from_title
from app.llm.mock import MockLLM

HEADER = "Alex Sampleton\nBackend Developer\n"


@pytest.mark.parametrize("raw, secret, tag", [
    ("Mail alex.s+cv@example.co.uk now", "alex.s", "[EMAIL]"),
    ("Phone: 555-0142", "0142", "[PHONE]"),
    ("+44 20 7946 0101", "7946", "[PHONE]"),
    ("(020) 7946 0101", "7946", "[PHONE]"),
    ("see https://example.com/alex", "example.com", "[URL]"),
    ("github.com/alexs", "alexs", "[URL]"),
    ("LinkedIn: alex-sampleton", "alex-sampleton", "[URL]"),
    ("Twitter: @alexs", "alexs", "[URL]"),
    ("Date of birth: 12/03/1998", "1998", "[DOB]"),
    ("DOB 3 March 1998", "1998", "[DOB]"),
    ("Born on March 3, 1998", "1998", "[DOB]"),
    ("Age: 27", "27", "[AGE]"),
    ("a 27-year-old developer", "27", "[AGE]"),
    ("Gender: Male", "Male", "[GENDER]"),
    ("In this role she led testing", "she", "[GENDER]"),
    ("Address: 1 Example Street, Sampletown", "Sampletown", "[ADDRESS]"),
    ("Lives at 14 Long Example Road, Sampletown", "Example", "[ADDRESS]"),
])
def test_identifiers_are_replaced(raw, secret, tag):
    result = anonymise(raw).text
    assert secret not in result
    assert tag in result


@pytest.mark.parametrize("text", [
    "Developer, 2019 - 2021 and 03/2020 - 06/2024",
    "2015 2016 2017",
    "Python 3.11, Node.js, ASP.NET, Socket.IO, C++ and C#",
    "Processed 20000000 rows per day",
    "MS Computer Science",
    "9 years of experience",
])
def test_ordinary_cv_text_is_untouched(text, taxonomy):
    assert anonymise(text, protected_terms=taxonomy.terms).text == text


def test_header_name_is_scrubbed_everywhere():
    result = anonymise(HEADER + "Skills\nSampleton maintained a library. ALEX SAMPLETON").text
    assert "sampleton" not in result.lower()
    assert "alex" not in result.lower()
    assert "Backend Developer" in result


def test_known_names_and_ner_entities(taxonomy):
    ner = lambda text: [("Riley Placeholder", "PERSON"), ("Sampletown", "GPE"), ("Java", "GPE"), ("Kafka", "PERSON")]
    result = anonymise("Java and Kafka work with Riley Placeholder in Sampletown. Thanks to Morgan.",
                       ner, taxonomy.terms, known_names=["Morgan"]).text
    assert result == "Java and Kafka work with [NAME] in [LOCATION]. Thanks to [NAME]."


@pytest.mark.parametrize("name", ["Ruby Chenworth", "Candidate C", "Taylor Swift Sampleton"])
def test_names_containing_a_skill_word_are_still_redacted(name, taxonomy):
    rest = "\nBackend Developer\nSkills\nRuby, C and Swift"
    assert anonymise(name + rest, protected_terms=taxonomy.terms).text == "[NAME]" + rest
    by_ner = anonymise(f"Skills\nReported to {name}.", lambda t: [(name, "PERSON")], taxonomy.terms).text
    assert by_ner == "Skills\nReported to [NAME]."


def test_hide_words_ignores_case_and_matches_whole_words():
    assert hide_words("Acme Ltd, ACME and Acmeology. C++ at acme.", ["acme", "c++"]) == (
        "[HIDDEN] Ltd, [HIDDEN] and Acmeology. [HIDDEN] at [HIDDEN].", 4)


def test_anonymise_is_idempotent():
    once = anonymise(HEADER + "alex@example.com | Phone: 555-0142 | Address: 1 Example Street").text
    assert anonymise(once).text == once


def test_pii_gate_reports_kinds_only():
    assert find_structured_pii("a@example.com and Phone: 555-0142") == ["email", "phone"]
    assert find_structured_pii("[EMAIL] [PHONE] worked 2019 - 2021") == []


def test_extraction_refuses_text_with_identifiers(taxonomy):
    llm = MockLLM(taxonomy)
    with pytest.raises(PIIDetectedError):
        extract_cv("Python developer, a@example.com", llm, taxonomy)
    assert llm.prompts == []


def test_parse_docx_reads_header_and_tables_and_marks_headings():
    document = docx.Document()
    document.sections[0].header.paragraphs[0].text = "Alex Sampleton"
    document.add_paragraph("SKILLS")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Python", "Four years building services"
    buffer = io.BytesIO()
    document.save(buffer)
    text = parse_cv(buffer.getvalue(), "cv.DOCX")
    assert "Alex Sampleton" in text and "## SKILLS" in text and "Python | Four years" in text


@pytest.mark.parametrize("data, name", [(b"hello", "cv.txt"), (b"not a pdf", "cv.pdf"), (b"no", "cv.docx")])
def test_bad_files_raise_readable_errors(data, name):
    with pytest.raises(CVParseError):
        parse_cv(data, name)


def test_synthetic_cvs_leave_no_identifiers(taxonomy):
    files = list((ROOT / "data" / "synthetic_cvs").iterdir())
    assert len(files) == 3
    for path in files:
        raw = parse_cv(path.read_bytes(), path.name)
        assert "SYNTHETIC" in raw
        text = anonymise(raw, protected_terms=taxonomy.terms).text
        assert find_structured_pii(text, taxonomy.terms) == []
        assert text.startswith("[NAME]")
        assert not any(s in text for s in ("example.com", "7946", "Sampletown", "example-candidate"))


def test_invalid_llm_output_falls_back_to_keyword_scan(taxonomy):
    log = EventLog("t")
    profile = extract_cv("Skills\nPython and Docker in daily use", MockLLM(taxonomy, ["not json"]), taxonomy, log)
    assert [s.name for s in profile.skills] == ["Python", "Docker"]
    assert log.of("extraction_fallback")[0]["stage"] == "cv"


@pytest.mark.parametrize("title, expected", [
    ("Junior Backend Developer", "junior"), ("Sr. Engineer", "senior"), ("Staff Engineer", "lead"),
    ("Software Engineering Intern", "intern"), ("Mid-level Frontend Engineer", "mid"),
    ("Internal Tools Developer", None), ("Data Engineer", None), ("Senior Lead Engineer", "lead")])
def test_seniority_rule(title, expected):
    assert seniority_from_title(title) == expected


def test_title_rule_beats_llm_and_is_logged(taxonomy):
    log = EventLog("t")
    jd = extract_jd("Senior Data Engineer", "Required:\n- Python\nPreferred:\n- Docker", MockLLM(taxonomy), taxonomy, log)
    assert jd.seniority == "senior"
    assert [s.name for s in jd.required_skills] == ["Python"]
    assert [s.name for s in jd.preferred_skills] == ["Docker"]
    assert log.of("seniority_disagreement")[0]["llm"] == "mid"
