import pytest

import replan.llm


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    """Ask busy models again at once, instead of after a few seconds."""
    monkeypatch.setattr(replan.llm, "PAUSE_SECONDS", 0)
