"""The platform agent image declares its OCI title label.

Without `org.opencontainers.image.title`, registry listings and image
inspections cannot identify the image by name. The `platform` stage of
deploy/docker/Dockerfile sets `LABEL org.opencontainers.image.title="platform-agent"`
before `ARG KUBE_AGENTS_VERSION` / `ENV KUBE_AGENTS_VERSION`, keeping the
version `ENV` as the stage's final instruction and adding no filesystem layer.

These tests read the Dockerfile as instructions (via `_stages` from
`test_agent_image_npm_layers`) and verify that:

- the `platform` stage declares `org.opencontainers.image.title="platform-agent"`;
- removing or changing that `LABEL` instruction is caught.
"""

from __future__ import annotations

import re
import shlex
import unittest
from pathlib import Path

from test_agent_image_npm_layers import _stages

DOCKERFILE_PATH = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "Dockerfile"
PLATFORM_STAGE = "platform"
LABEL_PREFIX_RE = re.compile(r"^LABEL\s+", re.IGNORECASE)
DOUBLE_QUOTE = '"'
OCI_TITLE_LABEL_KEY = "org.opencontainers.image.title"
OCI_TITLE_LABEL_VALUE = "platform-agent"
EXPECTED_LABEL_LINE = f'LABEL {OCI_TITLE_LABEL_KEY}="{OCI_TITLE_LABEL_VALUE}"\n'


def _parse_label_tokens(body: str) -> list[str]:
    """Tokenize a Dockerfile LABEL body using double-quote-only quoting.

    Docker/BuildKit treats single quotes as literal characters in LABEL values,
    not as quote delimiters.
    """
    lexer = shlex.shlex(body, posix=True)
    lexer.quotes = DOUBLE_QUOTE
    lexer.whitespace_split = True
    return list(lexer)


def _stage_labels(instructions: list[str]) -> dict[str, str]:
    labels: dict[str, str] = {}
    for instruction in instructions:
        match = LABEL_PREFIX_RE.match(instruction)
        if not match:
            continue
        body = instruction[match.end() :].strip()
        tokens = _parse_label_tokens(body)
        if not tokens:
            continue
        if "=" not in tokens[0]:
            # Legacy two-argument form: `LABEL <key> <value>`
            labels[tokens[0]] = " ".join(tokens[1:])
            continue
        for token in tokens:
            if "=" in token:
                key, value = token.split("=", 1)
                labels[key] = value
    return labels


def problems(text: str) -> list[str]:
    stages = _stages(text)
    if PLATFORM_STAGE not in stages:
        return [f"there is no {PLATFORM_STAGE} stage"]
    labels = _stage_labels(stages[PLATFORM_STAGE])
    actual = labels.get(OCI_TITLE_LABEL_KEY)
    if actual != OCI_TITLE_LABEL_VALUE:
        return [
            f"{PLATFORM_STAGE} stage label {OCI_TITLE_LABEL_KEY!r} is "
            f"{actual!r}, expected {OCI_TITLE_LABEL_VALUE!r}"
        ]
    return []


class AgentImageOciTitleLabelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = DOCKERFILE_PATH.read_text(encoding="utf-8")

    def _changed(self, old: str, new: str) -> str:
        changed = self.text.replace(old, new, 1)
        self.assertNotEqual(changed, self.text, old)
        return changed

    def test_platform_stage_declares_oci_title_label(self) -> None:
        self.assertEqual([], problems(self.text))

    def test_missing_oci_title_label_is_caught(self) -> None:
        changed = self._changed(EXPECTED_LABEL_LINE, "")
        found = problems(changed)
        self.assertEqual(
            [
                f"{PLATFORM_STAGE} stage label {OCI_TITLE_LABEL_KEY!r} is "
                f"None, expected {OCI_TITLE_LABEL_VALUE!r}"
            ],
            found,
        )

    def test_wrong_oci_title_label_value_is_caught(self) -> None:
        changed = self._changed(
            EXPECTED_LABEL_LINE,
            f'LABEL {OCI_TITLE_LABEL_KEY}="wrong-agent"\n',
        )
        found = problems(changed)
        self.assertEqual(
            [
                f"{PLATFORM_STAGE} stage label {OCI_TITLE_LABEL_KEY!r} is "
                f"'wrong-agent', expected {OCI_TITLE_LABEL_VALUE!r}"
            ],
            found,
        )

    def test_single_quoted_oci_title_label_is_caught(self) -> None:
        changed = self._changed(
            EXPECTED_LABEL_LINE,
            f"LABEL {OCI_TITLE_LABEL_KEY}='{OCI_TITLE_LABEL_VALUE}'\n",
        )
        found = problems(changed)
        self.assertEqual(
            [
                f"{PLATFORM_STAGE} stage label {OCI_TITLE_LABEL_KEY!r} is "
                f"\"'{OCI_TITLE_LABEL_VALUE}'\", expected {OCI_TITLE_LABEL_VALUE!r}"
            ],
            found,
        )

    def test_legacy_two_arg_label_override_is_caught(self) -> None:
        changed = self._changed(
            EXPECTED_LABEL_LINE,
            f"{EXPECTED_LABEL_LINE}LABEL {OCI_TITLE_LABEL_KEY} wrong-agent\n",
        )
        found = problems(changed)
        self.assertEqual(
            [
                f"{PLATFORM_STAGE} stage label {OCI_TITLE_LABEL_KEY!r} is "
                f"'wrong-agent', expected {OCI_TITLE_LABEL_VALUE!r}"
            ],
            found,
        )

    def test_missing_platform_stage_is_caught(self) -> None:
        changed = self._changed(
            f"FROM agent-base AS {PLATFORM_STAGE}\n",
            "FROM agent-base AS other\n",
        )
        self.assertEqual([f"there is no {PLATFORM_STAGE} stage"], problems(changed))


if __name__ == "__main__":
    unittest.main()
