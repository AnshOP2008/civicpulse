"""Round-3 router: preference order, fallback when weights are absent, and the drainage/water live miss."""
import pytest

from app.ml import classifier


@pytest.fixture
def reset_classifier():
    yield
    classifier._model = None          # the next caller reloads with the test-session settings


def test_round3_router_is_preferred_over_muril():
    assert [d.name for d in classifier.FT_DIRS] == ["routing_ft_e5l", "routing_ft"]


def test_falls_back_to_the_embedding_or_tfidf_head_when_no_weights(monkeypatch, tmp_path, reset_classifier):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "use_finetuned_router", True)
    monkeypatch.setattr(classifier, "FT_DIRS", [tmp_path / "missing_a", tmp_path / "missing_b"])
    classifier.load(force=True)
    assert classifier.active_features() in ("e5", "tfidf")
    assert classifier.predict("teen din se nal mein paani nahi aa raha")["available"]


def test_round3_router_sends_a_blocked_drain_to_drainage():
    d = classifier.MODELS_DIR / "routing_ft_e5l"
    if not (d / "model.safetensors").exists():
        pytest.skip("round-3 weights not present")
    m = classifier.FineTuned(d)
    p = m.predict_proba(["Gali mein naali jaam hai, ganda paani sadak par aa raha hai"])[0]
    assert m.classes_[p.argmax()] == "drainage" and p.max() >= 0.75
