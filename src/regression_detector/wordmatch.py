"""A stand-in for a model, for demonstrations and tests. It is not AI.

It reads lines such as "- billing: refund, invoice" from the prompt and picks the category whose
words appear most often in the email. So, like a real model, it gets worse when the prompt does.
"""

import json
import random
import re
from typing import Any

from .llm import Message, Reply
from .models import Category

_LINE = re.compile(rf"^\s*- ({'|'.join(Category)}): (.+)$", re.MULTILINE)


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


class WordMatch:
    def __init__(self, error_percent: float = 0, seed: int | None = None) -> None:
        """Above 0, it answers at random this often, to imitate a model that varies by chance."""
        self.name = f"wordmatch:{error_percent:g}" if error_percent else "wordmatch"
        self._error_rate = error_percent / 100
        self._random = random.Random(seed)

    def complete(self, messages: list[Message], schema: dict[str, Any]) -> Reply:
        email = messages[-1]["content"].removeprefix("Subject:").strip()
        found = _words(email)
        best, best_count = Category.GENERAL, 0
        for name, description in _LINE.findall(messages[0]["content"]):
            count = len(found & _words(description))
            if name != Category.GENERAL and count > best_count:
                best, best_count = Category(name), count
        if self._random.random() < self._error_rate:
            best = self._random.choice(list(Category))
        summary = email.splitlines()[0]
        return Reply(text=json.dumps({"category": best, "summary": summary}))
