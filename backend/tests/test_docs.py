"""docs/PAPER_MAPPING.md must point at code that exists."""
import ast
import re

from app.core.settings import ROOT


def test_every_function_in_the_paper_mapping_exists():
    text = (ROOT / "docs" / "PAPER_MAPPING.md").read_text("utf-8")
    references = re.findall(r"`(backend/[\w/]+\.py)::([\w.]+)`", text)
    assert len(references) >= 25
    for path, name in references:
        tree = ast.parse((ROOT / path).read_text("utf-8"))
        names = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        names |= {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        names |= {f"{c.name}.{m.name}" for c in tree.body if isinstance(c, ast.ClassDef) for m in c.body if isinstance(m, ast.FunctionDef)}
        assert name in names, f"{path}::{name}"
