"""The platform agent image carries the OCI title label.

Inspecting a pulled platform agent image or listing it in a container registry
should identify it as ``platform-agent`` via ``org.opencontainers.image.title``.

These tests read deploy/docker/Dockerfile as instructions (comments dropped,
continuation lines joined) and hold that:

- the final ``platform`` stage declares
  ``LABEL org.opencontainers.image.title="platform-agent"``;
- the check fails if the label is missing, has another value, or is moved to a
  different stage.
"""

from __future__ import annotations

import re
import shlex
import unittest
from pathlib import Path

_DOCKERFILE = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "Dockerfile"
_PLATFORM_STAGE = "platform"
_LABEL_NAME = "org.opencontainers.image.title"
_LABEL_VALUE = "platform-agent"
_COMMENT_PREFIX = "#"
_LINE_CONTINUATION = "\\"
_LABEL_ASSIGNMENT = "="
_LEGACY_LABEL_MIN_TOKENS = 2
_FROM_RE = re.compile(r"^FROM\s", re.IGNORECASE)
_FROM_AS_RE = re.compile(r"^FROM\s+.*\s+AS\s+(\S+)$", re.IGNORECASE)
_LABEL_RE = re.compile(r"^LABEL\s+(.*)$", re.IGNORECASE)


def _instructions(text: str) -> list[str]:
    """Return Dockerfile instructions with comments dropped and continuations joined."""
    out: list[str] = []
    current = ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith(_COMMENT_PREFIX) or (not current and not line):
            continue
        if line.endswith(_LINE_CONTINUATION):
            current += line[:-1] + " "
            continue
        out.append(current + line)
        current = ""
    if current:
        out.append(current)
    return out


def _stages(text: str) -> dict[str, list[str]]:
    """Group parsed Dockerfile instructions by stage name."""
    stages: dict[str, list[str]] = {}
    name = ""
    for instruction in _instructions(text):
        if _FROM_RE.match(instruction):
            match = _FROM_AS_RE.match(instruction)
            name = match.group(1) if match else f"<unnamed {len(stages)}>"
            stages[name] = [instruction]
        elif name:
            stages[name].append(instruction)
    return stages


def _stage_labels(instructions: list[str]) -> dict[str, str]:
    """Extract effective LABEL key/value pairs from a stage's instructions."""
    labels: dict[str, str] = {}
    for instruction in instructions:
        match = _LABEL_RE.match(instruction)
        if not match:
            continue
        rest = match.group(1).strip()
        tokens = shlex.split(rest)
        if not tokens:
            continue
        if _LABEL_ASSIGNMENT in tokens[0]:
            for token in tokens:
                if _LABEL_ASSIGNMENT in token:
                    name, value = token.split(_LABEL_ASSIGNMENT, 1)
                    labels[name] = value
        elif len(tokens) >= _LEGACY_LABEL_MIN_TOKENS:
            # Legacy `LABEL <key> <value>` form.
            labels[tokens[0]] = " ".join(tokens[1:])
    return labels


def check_platform_title_label(text: str) -> list[str]:
    """Return any problems with the platform stage's OCI title label."""
    stages = _stages(text)
    if _PLATFORM_STAGE not in stages:
        return [f"Dockerfile has no '{_PLATFORM_STAGE}' stage"]
    labels = _stage_labels(stages[_PLATFORM_STAGE])
    actual = labels.get(_LABEL_NAME)
    if actual != _LABEL_VALUE:
        return [
            f"stage '{_PLATFORM_STAGE}' must set LABEL {_LABEL_NAME}={_LABEL_VALUE!r} "
            f"(got {actual!r})"
        ]
    return []


class PlatformImageLabelTest(unittest.TestCase):
    """The platform stage of deploy/docker/Dockerfile declares the OCI title label."""

    def test_dockerfile_declares_platform_title_label(self) -> None:
        text = _DOCKERFILE.read_text(encoding="utf-8")
        self.assertEqual(check_platform_title_label(text), [])

    def test_missing_label_is_reported(self) -> None:
        text = _DOCKERFILE.read_text(encoding="utf-8")
        expected_line = f'LABEL {_LABEL_NAME}="{_LABEL_VALUE}"\n'
        self.assertIn(expected_line, text)
        without_label = text.replace(expected_line, "", 1)
        self.assertTrue(check_platform_title_label(without_label))

    def test_wrong_value_is_reported(self) -> None:
        text = _DOCKERFILE.read_text(encoding="utf-8")
        expected_line = f'LABEL {_LABEL_NAME}="{_LABEL_VALUE}"'
        wrong_line = f'LABEL {_LABEL_NAME}="other-image"'
        self.assertIn(expected_line, text)
        with_wrong_value = text.replace(expected_line, wrong_line, 1)
        self.assertTrue(check_platform_title_label(with_wrong_value))

    def test_label_in_other_stage_does_not_satisfy_platform(self) -> None:
        sample = (
            "FROM scratch AS agent-base\n"
            f'LABEL {_LABEL_NAME}="{_LABEL_VALUE}"\n'
            "FROM agent-base AS platform\n"
            "USER 10000:10000\n"
        )
        self.assertTrue(check_platform_title_label(sample))


if __name__ == "__main__":
    unittest.main()
