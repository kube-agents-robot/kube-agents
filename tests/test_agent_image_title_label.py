"""The platform agent image carries the standard OCI title label.

Registry listings and image inspections rely on org.opencontainers.image.title
to identify a pulled artifact. This test reads deploy/docker/Dockerfile as
instructions and holds that the final `platform` stage declares
`LABEL org.opencontainers.image.title="platform-agent"`.

Negative checks run against mutated copies of the Dockerfile so a reader that
matches nothing cannot pass.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from test_agent_image_npm_layers import _stages

_DOCKERFILE = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "Dockerfile"
_STAGE = "platform"
_EXPECTED_LABEL = 'LABEL org.opencontainers.image.title="platform-agent"'
_TITLE_LABEL_RE = re.compile(
    r'^LABEL\s+(?:.*\s+)?org\.opencontainers\.image\.title="platform-agent"(?:\s|$)'
)


def problems(text: str) -> list[str]:
    """Return any violations of the platform stage OCI title label contract."""
    stages = _stages(text)
    if _STAGE not in stages:
        return [f"there is no {_STAGE} stage"]
    if not any(_TITLE_LABEL_RE.match(inst) for inst in stages[_STAGE]):
        return [f"{_STAGE} does not declare {_EXPECTED_LABEL}"]
    return []


class AgentImageTitleLabelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = _DOCKERFILE.read_text(encoding="utf-8")

    def _changed(self, old: str, new: str) -> str:
        changed = self.text.replace(old, new, 1)
        self.assertNotEqual(changed, self.text, old)
        return changed

    def test_platform_stage_declares_oci_title_label(self) -> None:
        self.assertEqual([], problems(self.text))

    def test_missing_label_is_caught(self) -> None:
        changed = self._changed(f"{_EXPECTED_LABEL}\n", "")
        self.assertEqual(
            [f"{_STAGE} does not declare {_EXPECTED_LABEL}"],
            problems(changed),
        )

    def test_wrong_label_value_is_caught(self) -> None:
        changed = self._changed(
            _EXPECTED_LABEL,
            'LABEL org.opencontainers.image.title="other-agent"',
        )
        self.assertEqual(
            [f"{_STAGE} does not declare {_EXPECTED_LABEL}"],
            problems(changed),
        )

    def test_commented_label_is_caught(self) -> None:
        changed = self._changed(_EXPECTED_LABEL, f"# {_EXPECTED_LABEL}")
        self.assertEqual(
            [f"{_STAGE} does not declare {_EXPECTED_LABEL}"],
            problems(changed),
        )

    def test_label_moved_out_of_platform_stage_is_caught(self) -> None:
        changed = self._changed(f"{_EXPECTED_LABEL}\n", "")
        changed = changed.replace(
            "FROM scratch AS agent-base\n",
            f"FROM scratch AS agent-base\n{_EXPECTED_LABEL}\n",
            1,
        )
        self.assertEqual(
            [f"{_STAGE} does not declare {_EXPECTED_LABEL}"],
            problems(changed),
        )


if __name__ == "__main__":
    unittest.main()
