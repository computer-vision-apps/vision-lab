"""Read authored text for the command line from the one content file, `vision-lab.model.json`.

The web app owns the full contract (strict parsing, plural rules, parity checks in CI). The command line only
needs a few plain sentences for `--help`, so this reader is deliberately small: it takes messages under the
`cli.` prefix and fills simple `{name}` placeholders. A missing or damaged file yields empty text, never a raw
key and never a crash, because help text must not be able to stop the server from starting.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path

MAX_CONTENT_BYTES = 2_000_000  # the same ceiling the web app's strict parser applies
_PLACEHOLDER = re.compile(r"\{([A-Za-z][A-Za-z0-9_]*)\}")
_LANGUAGE = re.compile(r"([A-Za-z]{2,3})(?:[_.@-]|$)")  # `es`, `es_ES.UTF-8`; not `C` or `POSIX`


class Texts:
    """Messages for one language, falling back to the default language and then to an empty string."""

    def __init__(self, messages: Mapping[str, str], fallback: Mapping[str, str], language: str) -> None:
        self._messages = messages
        self._fallback = fallback
        self.language = language

    def __call__(self, key: str, **values: object) -> str:
        template = self._messages.get(key) or self._fallback.get(key) or ""
        return _PLACEHOLDER.sub(lambda match: str(values.get(match[1], "")), template)


EMPTY = Texts({}, {}, "")


def _messages(block: object) -> dict[str, str]:
    messages = block.get("messages") if isinstance(block, dict) else None
    if not isinstance(messages, dict):
        return {}
    return {key: text for key, text in messages.items() if isinstance(key, str) and isinstance(text, str)}


def language_from_environment(env: Mapping[str, str]) -> str | None:
    """The POSIX convention: LC_ALL, then LC_MESSAGES, then LANG (`es_ES.UTF-8` means Spanish)."""
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        match = _LANGUAGE.match(env.get(name, ""))
        if match is not None:
            return match[1].lower()
    return None


def load_texts(path: Path | None, language: str | None) -> Texts:
    """Language order: the explicit choice, then the default language of the file. Unknown codes use the default."""
    if path is None:
        return EMPTY
    try:
        if path.stat().st_size > MAX_CONTENT_BYTES:
            return EMPTY
        model = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return EMPTY
    locales = model.get("locales") if isinstance(model, dict) else None
    if not isinstance(locales, dict):
        return EMPTY
    default = str(model.get("defaultLocale", ""))
    chosen = language if language is not None and language in locales else default
    return Texts(_messages(locales.get(chosen)), _messages(locales.get(default)), chosen)
