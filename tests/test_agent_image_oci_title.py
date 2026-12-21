"""The platform agent image carries the standard OCI title label.

Without `org.opencontainers.image.title`, registry listings and `docker inspect`
do not identify which image a pulled artifact is. The `platform` stage of
deploy/docker/Dockerfile sets `LABEL org.opencontainers.image.title="platform-agent"`
after `USER 10000:10000` and before `ARG KUBE_AGENTS_VERSION`, keeping
`ENV KUBE_AGENTS_VERSION=${KUBE_AGENTS_VERSION}` as the final instruction so the
per-commit cache boundary is preserved.

These tests read the Dockerfile as instructions and verify that:

- the `platform` stage declares `LABEL org.opencontainers.image.title="platform-agent"`
  exactly once, with no conflicting `org.opencontainers.image.title` label;
- the label sits after `USER 10000:10000` and before `ARG KUBE_AGENTS_VERSION`;
- `ENV KUBE_AGENTS_VERSION=${KUBE_AGENTS_VERSION}` remains the final instruction
  of the `platform` stage.

Each check also runs against a mutated copy of the Dockerfile that breaks it.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

try:
    from test_agent_image_npm_layers import _stages
except ModuleNotFoundError:
    from tests.test_agent_image_npm_layers import _stages

_DOCKERFILE = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "Dockerfile"
_STAGE = "platform"
_TITLE_KEY = "org.opencontainers.image.title"
_EXPECTED_LABEL = f'LABEL {_TITLE_KEY}="platform-agent"'
_USER_LINE = "USER 10000:10000"
_VERSION_ARG = "ARG KUBE_AGENTS_VERSION"
_VERSION_ENV = "ENV KUBE_AGENTS_VERSION=${KUBE_AGENTS_VERSION}"
_LABEL_RE = re.compile(r"LABEL\s", re.IGNORECASE)
_TITLE_KEY_RE = re.compile(rf"\b{re.escape(_TITLE_KEY)}\b")


def problems(text: str) -> list[str]:
    """Return invariant violations for the platform stage's OCI title label."""
    found: list[str] = []
    stages = _stages(text)
    instructions = stages.get(_STAGE)
    if not instructions:
        return [f"{_STAGE} stage is missing"]

    title_indices = [
        idx
        for idx, inst in enumerate(instructions)
        if _LABEL_RE.match(inst) and _TITLE_KEY_RE.search(inst)
    ]
    exact_indices = [idx for idx, inst in enumerate(instructions) if inst == _EXPECTED_LABEL]

    if len(exact_indices) != 1:
        found.append(f"{_STAGE} does not declare {_EXPECTED_LABEL} exactly once")
    if len(title_indices) != len(exact_indices):
        found.append(f"{_STAGE} has a conflicting {_TITLE_KEY} label")

    if instructions[-1] != _VERSION_ENV:
        found.append(f"{_STAGE} does not keep {_VERSION_ENV} as its final instruction")

    if len(exact_indices) == 1:
        label_idx = exact_indices[0]
        user_indices = [idx for idx, inst in enumerate(instructions) if inst == _USER_LINE]
        arg_indices = [idx for idx, inst in enumerate(instructions) if inst == _VERSION_ARG]
        if not user_indices or label_idx <= user_indices[-1]:
            found.append(f"{_STAGE} does not place {_EXPECTED_LABEL} after {_USER_LINE}")
        if not arg_indices or label_idx >= arg_indices[-1]:
            found.append(f"{_STAGE} does not place {_EXPECTED_LABEL} before {_VERSION_ARG}")

    return found


class AgentImageOciTitleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = _DOCKERFILE.read_text(encoding="utf-8")

    def _changed(self, old: str, new: str, count: int = 1) -> str:
        changed = self.text.replace(old, new, count)
        self.assertNotEqual(changed, self.text, old)
        return changed

    def _caught(self, changed: str, problem: str) -> None:
        self.assertIn(problem, "\n".join(problems(changed)))

    def test_dockerfile_sets_platform_oci_title_label(self) -> None:
        self.assertEqual([], problems(self.text))

    def test_missing_label_is_caught(self) -> None:
        self._caught(
            self._changed(f"{_EXPECTED_LABEL}\n", ""),
            f"does not declare {_EXPECTED_LABEL} exactly once",
        )

    def test_wrong_label_value_is_caught(self) -> None:
        self._caught(
            self._changed(_EXPECTED_LABEL, f'LABEL {_TITLE_KEY}="wrong-agent"'),
            f"does not declare {_EXPECTED_LABEL} exactly once",
        )

    def test_conflicting_title_label_is_caught(self) -> None:
        for extra in (
            f'LABEL {_TITLE_KEY}="other"',
            f'label {_TITLE_KEY}="other"',
            f'LABEL\t{_TITLE_KEY}="other"',
        ):
            with self.subTest(extra=extra):
                self._caught(
                    self._changed(
                        f"{_EXPECTED_LABEL}\n",
                        f"{_EXPECTED_LABEL}\n{extra}\n",
                    ),
                    f"has a conflicting {_TITLE_KEY} label",
                )

    def test_label_after_version_env_is_caught(self) -> None:
        moved = self._changed(f"{_EXPECTED_LABEL}\n", "")
        moved = moved.replace(
            f"{_VERSION_ENV}\n",
            f"{_VERSION_ENV}\n{_EXPECTED_LABEL}\n",
            1,
        )
        self._caught(moved, f"does not keep {_VERSION_ENV} as its final instruction")
        self._caught(moved, f"does not place {_EXPECTED_LABEL} before {_VERSION_ARG}")

    def test_label_before_user_is_caught(self) -> None:
        moved = self._changed(f"{_EXPECTED_LABEL}\n", "")
        moved = moved.replace(
            f"{_USER_LINE}\n",
            f"{_EXPECTED_LABEL}\n{_USER_LINE}\n",
            1,
        )
        self._caught(moved, f"does not place {_EXPECTED_LABEL} after {_USER_LINE}")


if __name__ == "__main__":
    unittest.main()
