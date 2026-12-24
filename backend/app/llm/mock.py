"""Deterministic stand-in for an LLM. It copies from the prompt; it does not reason.

`queue` lets tests force exact raw replies (including broken ones), used first.
`prompts` records everything sent, so tests can assert what the LLM saw.
"""
from __future__ import annotations

import json
import re

from pydantic import BaseModel

from app.llm.base import LLMClient, Prompt, RawCompletion
from app.scoring.keypoint_scorer import split_units
from app.skills.taxonomy import Taxonomy

_LEVEL = re.compile(r"\b(beginner|intermediate|advanced)\b", re.I)
_YEARS = re.compile(r"(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\b", re.I)


def _section(text: str, tag: str) -> str:
    match = re.search(rf"<{tag}\b[^>]*>\n(.*?)\n</{tag}>", text, re.S)
    return match.group(1) if match else ""


class MockLLM(LLMClient):
    def __init__(self, taxonomy: Taxonomy, queue: list[str] | None = None):
        self._taxonomy = taxonomy
        self.queue = list(queue or [])
        self.prompts: list[Prompt] = []

    def _complete(self, prompt: Prompt, schema: type[BaseModel]) -> RawCompletion:
        self.prompts.append(prompt)
        if self.queue:
            return RawCompletion(self.queue.pop(0), "mock")
        reply = getattr(self, f"_{schema.__name__.lower()}")(prompt.user)
        return RawCompletion(json.dumps(reply), "mock", len(prompt.user.split()), len(str(reply).split()))

    def _cvprofile(self, user: str) -> dict:
        text = _section(user, "cv_data")
        best: dict[str, dict] = {}
        for line in text.splitlines():
            for position, (key, evidence) in enumerate(self._taxonomy.scan(line)):
                # Only the first skill on a line owns the level stated on that line.
                level = _LEVEL.search(line) if position == 0 else None
                years = _YEARS.search(line) if level else None
                if key not in best or (level and not best[key]["claimed_level"]):
                    best[key] = {"name": self._taxonomy.display(key),
                                 "evidence": evidence.lstrip("-•* ")[:300],
                                 "years": float(years.group(1)) if years else None,
                                 "claimed_level": level.group(1).lower() if level else None}
        return {"skills": list(best.values()), "projects": [], "total_experience_years": None,
                "education_level": None}

    def _jdprofile(self, user: str) -> dict:
        required, preferred, target = [], [], None
        for line in _section(user, "jd_data").splitlines():
            if re.match(r"\W*(required|requirements|must have)", line, re.I):
                target = required
            elif re.match(r"\W*(preferred|nice to have|bonus)", line, re.I):
                target = preferred
            elif target is not None:
                target += [{"name": self._taxonomy.display(k), "context": c.lstrip("-•* ")}
                           for k, c in self._taxonomy.scan(line)]
        return {"title": _section(user, "job_title"), "seniority": "mid",
                "required_skills": required, "preferred_skills": preferred}

    def _generatedquestion(self, user: str) -> dict:
        skill = re.search(r"^Skill: (.+)$", user, re.M).group(1)
        tier = int(re.search(r"^Target tier: (\d)", user, re.M).group(1))
        asked = [q for q in _section(user, "asked_questions").splitlines() if q.startswith("- ")]
        passages = re.findall(r'<passage id="([^"]*)" title="([^"]*)">\n(.*?)\n</passage>', user, re.S)
        if passages:
            pid, title, body = passages[len(asked) % len(passages)]
            facts = [u for u in split_units(body) if len(u.split()) >= 6][:4]
        else:
            pid, title = None, "core concepts"
            facts = [f"{skill} addresses a specific problem and has a clear purpose.",
                     f"{skill} has typical use cases and known limitations.",
                     f"Good practice with {skill} includes testing and monitoring."]
        while len(facts) < 3:
            facts.append(f"{skill} should be applied with its trade-offs in mind.")
        stem = {1: "Explain the main ideas of", 2: "Describe how you would apply",
                3: "Evaluate the trade-offs involved in"}[tier]
        return {"question": f"[{skill}] {stem} {title.lower()}. (variant {len(asked) + 1})",
                "reference_answer": " ".join(facts),
                "key_points": [{"text": f, "weight": 1.0, "source_passage_ids": [pid] if pid else []}
                               for f in facts],
                "bloom_level": {1: "understand", 2: "apply", 3: "evaluate"}[tier]}

    def _feedbacktext(self, user: str) -> dict:
        items = []
        for name, body in re.findall(r"^### Skill: (.+?)\n(.*?)(?=^### Skill: |\Z)", user, re.S | re.M):
            missed = re.findall(r"^- Missed: (.+)$", body, re.M)
            text = (f"Review these points: {' '.join(missed[:2])}" if missed
                    else "Practise giving fuller explanations.")
            items.append({"skill": name, "feedback": text,
                          "source_passage_ids": re.findall(r'<passage id="([^"]*)"', body)[:1]})
        return {"summary": "Mock feedback assembled from the missed key points.", "items": items}
