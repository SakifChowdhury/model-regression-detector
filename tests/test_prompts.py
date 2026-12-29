from pathlib import Path

import pytest

from regression_detector.prompts import PromptError, list_prompt_ids, load_prompt

REAL = Path(__file__).parent.parent / "prompts"
VALID = "id: a\ndate: 2026-01-01\nsystem: Sort emails.\nexamples: []\n"


@pytest.mark.parametrize("prompt_id", list_prompt_ids(REAL))
def test_every_real_prompt_loads(prompt_id):
    assert load_prompt(prompt_id, REAL).id == prompt_id


def test_the_real_prompts_are_found():
    assert {"v1", "v2"} <= set(list_prompt_ids(REAL))


def test_missing_prompt_lists_what_exists(tmp_path):
    (tmp_path / "a.yaml").write_text(VALID)
    with pytest.raises(PromptError, match="available: a"):
        load_prompt("b", tmp_path)


@pytest.mark.parametrize("prompt_id", ["", "../a", "x/../../a", "C:\\a", ".."])
def test_id_cannot_leave_the_folder(tmp_path, prompt_id):
    (tmp_path / "a.yaml").write_text(VALID)
    folder = tmp_path / "prompts"
    folder.mkdir()
    with pytest.raises(PromptError, match="not a valid prompt ID"):
        load_prompt(prompt_id, folder)


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"just text",
        b"id: [",
        b"\xff\xfe\x00",
        VALID.replace("id: a", "id: other").encode(),
        VALID.replace("Sort emails.", '" "').encode(),
        VALID.replace("system:", "sytem:").encode(),
        VALID.replace("[]", "[{email: {body: x}, answer: {category: nope, summary: s}}]").encode(),
    ],
)
def test_broken_file_gives_a_clear_error(tmp_path, content):
    (tmp_path / "a.yaml").write_bytes(content)
    with pytest.raises(PromptError, match="a.yaml"):
        load_prompt("a", tmp_path)
