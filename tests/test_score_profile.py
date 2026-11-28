import pytest

import score


@pytest.fixture
def profile_path(tmp_path, monkeypatch):
    path = tmp_path / "candidate_profile.md"
    monkeypatch.setattr(score, "PROFILE_PATH", path)
    score.load_profile.cache_clear()
    yield path
    score.load_profile.cache_clear()


def test_missing_profile_gives_clear_error(profile_path):
    with pytest.raises(score.MissingProfileError, match="candidate_profile.example.md"):
        score.load_profile()


def test_profile_is_read_on_first_use(profile_path, monkeypatch):
    profile_path.write_text("Physicist who likes data")
    prompts = []
    monkeypatch.setattr(score, "ask_model", lambda prompt, group: prompts.append(prompt) or '{"fit_score": 7}')
    rating = score.score_job({"title": "Data Scientist", "text": "Posting"}, {})
    assert rating == {"fit_score": 7}
    assert "Physicist who likes data" in prompts[0]
