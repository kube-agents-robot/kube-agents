"""The platform agent image carries the standard OCI title label.

Registry listings and image inspections rely on org.opencontainers.image.title
to identify a pulled artifact. This test reads deploy/docker/Dockerfile as
instructions and holds that the effective value of
`org.opencontainers.image.title` in the final `platform` stage is
`"platform-agent"`.

Negative checks run against mutated copies of the Dockerfile so a reader that
matches nothing cannot pass.
"""

from __future__ import annotations

import re
import shlex
import unittest
from pathlib import Path

from test_agent_image_npm_layers import _stages

_DOCKERFILE = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "Dockerfile"
_STAGE = "platform"
_LABEL_KEY = "org.opencontainers.image.title"
_EXPECTED_TITLE = "platform-agent"
_EXPECTED_LABEL = f'LABEL {_LABEL_KEY}="{_EXPECTED_TITLE}"'
_LABEL_PREFIX_RE = re.compile(r"^LABEL\s+", re.IGNORECASE)
_AGENT_BASE_FROM = "FROM scratch AS agent-base\n"


def _effective_title(instructions: list[str]) -> str | None:
    """Resolve the last org.opencontainers.image.title assignment in a stage."""
    effective: str | None = None
    for inst in instructions:
        match = _LABEL_PREFIX_RE.match(inst)
        if not match:
            continue
        tokens = shlex.split(inst[match.end() :])
        if not tokens:
            continue
        if "=" in tokens[0]:
            for token in tokens:
                if "=" not in token:
                    continue
                key, _, value = token.partition("=")
                if key == _LABEL_KEY:
                    effective = value
        elif len(tokens) > 1 and tokens[0] == _LABEL_KEY:
            effective = " ".join(tokens[1:])
    return effective


def problems(text: str) -> list[str]:
    """Return any violations of the platform stage OCI title label contract."""
    stages = _stages(text)
    if _STAGE not in stages:
        return [f"there is no {_STAGE} stage"]
    effective = _effective_title(stages[_STAGE])
    if effective != _EXPECTED_TITLE:
        return [f"{_STAGE} does not declare {_EXPECTED_LABEL} (effective: {effective!r})"]
    return []


class AgentImageTitleLabelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = _DOCKERFILE.read_text(encoding="utf-8")

    def _changed(self, old: str, new: str, text: str | None = None) -> str:
        source = self.text if text is None else text
        changed = source.replace(old, new, 1)
        self.assertNotEqual(changed, source, old)
        return changed

    def test_platform_stage_declares_oci_title_label(self) -> None:
        self.assertEqual([], problems(self.text))

    def test_missing_label_is_caught(self) -> None:
        changed = self._changed(f"{_EXPECTED_LABEL}\n", "")
        self.assertEqual(
            [f"{_STAGE} does not declare {_EXPECTED_LABEL} (effective: None)"],
            problems(changed),
        )

    def test_wrong_label_value_is_caught(self) -> None:
        changed = self._changed(
            _EXPECTED_LABEL,
            f'LABEL {_LABEL_KEY}="other-agent"',
        )
        self.assertEqual(
            [f"{_STAGE} does not declare {_EXPECTED_LABEL} (effective: 'other-agent')"],
            problems(changed),
        )

    def test_overridden_label_is_caught(self) -> None:
        for replacement in (
            f'{_EXPECTED_LABEL}\nLABEL {_LABEL_KEY}="other-agent"',
            f'{_EXPECTED_LABEL} {_LABEL_KEY}="other-agent"',
        ):
            with self.subTest(replacement=replacement):
                changed = self._changed(_EXPECTED_LABEL, replacement)
                self.assertEqual(
                    [f"{_STAGE} does not declare {_EXPECTED_LABEL} (effective: 'other-agent')"],
                    problems(changed),
                )

    def test_commented_label_is_caught(self) -> None:
        changed = self._changed(_EXPECTED_LABEL, f"# {_EXPECTED_LABEL}")
        self.assertEqual(
            [f"{_STAGE} does not declare {_EXPECTED_LABEL} (effective: None)"],
            problems(changed),
        )

    def test_label_moved_out_of_platform_stage_is_caught(self) -> None:
        changed = self._changed(f"{_EXPECTED_LABEL}\n", "")
        changed = self._changed(
            _AGENT_BASE_FROM,
            f"{_AGENT_BASE_FROM}{_EXPECTED_LABEL}\n",
            text=changed,
        )
        self.assertEqual(
            [f"{_STAGE} does not declare {_EXPECTED_LABEL} (effective: None)"],
            problems(changed),
        )


if __name__ == "__main__":
    unittest.main()
