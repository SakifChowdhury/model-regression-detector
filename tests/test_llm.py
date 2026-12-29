import pytest

from regression_detector.llm import FakeModel, ModelSettingError, make_model


def test_model_is_a_setting():
    assert isinstance(make_model("fake"), FakeModel)


@pytest.mark.parametrize("spec", ["", "openrouter", "openrouter:", "ollama:x", "gpt", "fake:x"])
def test_unknown_model_setting(spec):
    with pytest.raises(ModelSettingError):
        make_model(spec)
