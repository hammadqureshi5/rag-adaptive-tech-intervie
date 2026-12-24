import pytest

from app.core.settings import load_settings
from app.pipeline import Services
from app.skills.taxonomy import Taxonomy


@pytest.fixture
def settings(tmp_path):
    cfg = load_settings(env={})
    cfg.llm.provider = "mock"
    cfg.scoring.calibration_file = str(tmp_path / "none.json")  # never pick up a real calibration
    cfg.paths.logs = str(tmp_path / "logs")
    return cfg


@pytest.fixture
def taxonomy(settings):
    return Taxonomy.load(settings.resolve(settings.paths.taxonomy))


@pytest.fixture
def services(settings):
    return Services.build(settings, use_models=False)
