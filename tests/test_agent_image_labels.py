"""The platform-agent image carries its OCI title label.

Registry listings and image inspection tools read `org.opencontainers.image.title`
from the OCI image config to identify a pulled image. The final `platform` stage
of deploy/docker/Dockerfile sets this static label before `ARG KUBE_AGENTS_VERSION`
so `ENV KUBE_AGENTS_VERSION` remains the last instruction in the stage and build
cache stays intact across commits.

Each check also runs against a mutated copy of the Dockerfile that breaks it,
so a reader that matches nothing cannot pass.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from test_agent_image_npm_layers import _stages

DOCKERFILE = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "Dockerfile"

PLATFORM_STAGE = "platform"
LABEL_PREFIX = "LABEL "
TITLE_LABEL_KEY = "org.opencontainers.image.title"
TITLE_LABEL_INSTRUCTION = 'LABEL org.opencontainers.image.title="platform-agent"'
VERSION_ARG_INSTRUCTION = "ARG KUBE_AGENTS_VERSION"
VERSION_ENV_INSTRUCTION = "ENV KUBE_AGENTS_VERSION=${KUBE_AGENTS_VERSION}"
WHITESPACE_RE = re.compile(r"\s+")


def _normalize(instruction: str) -> str:
    return WHITESPACE_RE.sub(" ", instruction).strip()


def problems(text: str) -> list[str]:
    """Return any OCI title label invariant violations in *text*."""
    found: list[str] = []
    stages = _stages(text)

    if PLATFORM_STAGE not in stages:
        found.append(f"there is no {PLATFORM_STAGE} stage")
        return found

    instructions = [_normalize(i) for i in stages[PLATFORM_STAGE]]
    title_indices = [
        idx
        for idx, instruction in enumerate(instructions)
        if instruction.startswith(LABEL_PREFIX) and TITLE_LABEL_KEY in instruction
    ]
    exact_indices = [
        idx for idx in title_indices if instructions[idx] == TITLE_LABEL_INSTRUCTION
    ]

    if len(exact_indices) != 1:
        found.append(
            f"{PLATFORM_STAGE} does not declare {TITLE_LABEL_INSTRUCTION!r} once"
        )
    if len(title_indices) != len(exact_indices):
        found.append(
            f"{PLATFORM_STAGE} declares an unexpected {TITLE_LABEL_KEY} label"
        )

    if VERSION_ARG_INSTRUCTION in instructions and exact_indices:
        version_arg_idx = instructions.index(VERSION_ARG_INSTRUCTION)
        if exact_indices[0] > version_arg_idx:
            found.append(
                f"{PLATFORM_STAGE} declares {TITLE_LABEL_INSTRUCTION!r} after "
                f"{VERSION_ARG_INSTRUCTION!r}"
            )

    return found


class AgentImageLabelsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = DOCKERFILE.read_text(encoding="utf-8")

    def _changed(self, old: str, new: str) -> str:
        changed = self.text.replace(old, new, 1)
        self.assertNotEqual(changed, self.text, old)
        return changed

    def test_platform_stage_sets_oci_title_label(self) -> None:
        self.assertEqual([], problems(self.text))

    def test_missing_label_is_caught(self) -> None:
        changed = self._changed(f"{TITLE_LABEL_INSTRUCTION}\n", "")
        self.assertIn(
            f"{PLATFORM_STAGE} does not declare {TITLE_LABEL_INSTRUCTION!r} once",
            problems(changed),
        )

    def test_wrong_label_value_is_caught(self) -> None:
        changed = self._changed(
            TITLE_LABEL_INSTRUCTION,
            'LABEL org.opencontainers.image.title="other-agent"',
        )
        found = problems(changed)
        self.assertIn(
            f"{PLATFORM_STAGE} does not declare {TITLE_LABEL_INSTRUCTION!r} once",
            found,
        )
        self.assertIn(
            f"{PLATFORM_STAGE} declares an unexpected {TITLE_LABEL_KEY} label",
            found,
        )

    def test_label_after_version_arg_is_caught(self) -> None:
        changed = self._changed(f"{TITLE_LABEL_INSTRUCTION}\n", "")
        changed = changed.replace(
            f"{VERSION_ENV_INSTRUCTION}\n",
            f"{VERSION_ENV_INSTRUCTION}\n{TITLE_LABEL_INSTRUCTION}\n",
            1,
        )
        self.assertIn(
            f"{PLATFORM_STAGE} declares {TITLE_LABEL_INSTRUCTION!r} after "
            f"{VERSION_ARG_INSTRUCTION!r}",
            problems(changed),
        )


if __name__ == "__main__":
    unittest.main()
