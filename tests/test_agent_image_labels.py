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
import shlex
import unittest
from pathlib import Path

from test_agent_image_npm_layers import _stages

DOCKERFILE = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "Dockerfile"

PLATFORM_STAGE = "platform"
LABEL_PREFIX = "LABEL "
KEY_VALUE_SEP = "="
TITLE_LABEL_KEY = "org.opencontainers.image.title"
TITLE_LABEL_VALUE = "platform-agent"
TITLE_LABEL_INSTRUCTION = f'LABEL {TITLE_LABEL_KEY}="{TITLE_LABEL_VALUE}"'
VERSION_ARG_INSTRUCTION = "ARG KUBE_AGENTS_VERSION"
VERSION_ARG_ASSIGN_PREFIX = f"{VERSION_ARG_INSTRUCTION}="
VERSION_ENV_INSTRUCTION = "ENV KUBE_AGENTS_VERSION=${KUBE_AGENTS_VERSION}"
WHITESPACE_RE = re.compile(r"\s+")


def _normalize(instruction: str) -> str:
    return WHITESPACE_RE.sub(" ", instruction).strip()


def _label_pairs(instruction: str) -> list[tuple[str, str]]:
    """Parse a normalized `LABEL ...` instruction into `(key, value)` pairs."""
    body = instruction[len(LABEL_PREFIX) :]
    tokens = shlex.split(body)
    if not tokens:
        return []
    if KEY_VALUE_SEP not in tokens[0]:
        return [(tokens[0], " ".join(tokens[1:]))]
    pairs: list[tuple[str, str]] = []
    for token in tokens:
        if KEY_VALUE_SEP in token:
            key, value = token.split(KEY_VALUE_SEP, 1)
            pairs.append((key, value))
    return pairs


def _is_version_arg(instruction: str) -> bool:
    return instruction == VERSION_ARG_INSTRUCTION or instruction.startswith(
        VERSION_ARG_ASSIGN_PREFIX
    )


def problems(text: str) -> list[str]:
    """Return any OCI title label invariant violations in *text*."""
    found: list[str] = []
    stages = _stages(text)

    if PLATFORM_STAGE not in stages:
        found.append(f"there is no {PLATFORM_STAGE} stage")
        return found

    instructions = [_normalize(i) for i in stages[PLATFORM_STAGE]]
    title_entries: list[tuple[int, str]] = []
    for idx, instruction in enumerate(instructions):
        if not instruction.startswith(LABEL_PREFIX):
            continue
        try:
            pairs = _label_pairs(instruction)
        except ValueError:
            found.append(
                f"{PLATFORM_STAGE} has an unparseable LABEL instruction: {instruction}"
            )
            continue
        for key, value in pairs:
            if key == TITLE_LABEL_KEY:
                title_entries.append((idx, value))

    exact_indices = [idx for idx, value in title_entries if value == TITLE_LABEL_VALUE]
    if len(exact_indices) != 1:
        found.append(
            f"{PLATFORM_STAGE} does not declare {TITLE_LABEL_KEY}={TITLE_LABEL_VALUE!r} once"
        )
    if len(title_entries) != len(exact_indices):
        found.append(
            f"{PLATFORM_STAGE} declares an unexpected {TITLE_LABEL_KEY} value"
        )

    version_arg_indices = [
        idx for idx, instruction in enumerate(instructions) if _is_version_arg(instruction)
    ]
    if not version_arg_indices:
        found.append(f"{PLATFORM_STAGE} does not declare {VERSION_ARG_INSTRUCTION!r}")
    elif exact_indices and exact_indices[0] > version_arg_indices[0]:
        found.append(
            f"{PLATFORM_STAGE} declares {TITLE_LABEL_KEY} after "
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
            f"{PLATFORM_STAGE} does not declare {TITLE_LABEL_KEY}={TITLE_LABEL_VALUE!r} once",
            problems(changed),
        )

    def test_wrong_label_value_is_caught(self) -> None:
        changed = self._changed(
            TITLE_LABEL_INSTRUCTION,
            'LABEL org.opencontainers.image.title="other-agent"',
        )
        found = problems(changed)
        self.assertIn(
            f"{PLATFORM_STAGE} does not declare {TITLE_LABEL_KEY}={TITLE_LABEL_VALUE!r} once",
            found,
        )
        self.assertIn(
            f"{PLATFORM_STAGE} declares an unexpected {TITLE_LABEL_KEY} value",
            found,
        )

    def test_label_after_version_arg_is_caught(self) -> None:
        for arg_replacement in (
            VERSION_ARG_INSTRUCTION,
            f"{VERSION_ARG_INSTRUCTION}=dev",
        ):
            with self.subTest(arg=arg_replacement):
                changed = self._changed(f"{TITLE_LABEL_INSTRUCTION}\n", "")
                changed = changed.replace(
                    f"{VERSION_ARG_INSTRUCTION}\n",
                    f"{arg_replacement}\n",
                    1,
                )
                changed = changed.replace(
                    f"{VERSION_ENV_INSTRUCTION}\n",
                    f"{VERSION_ENV_INSTRUCTION}\n{TITLE_LABEL_INSTRUCTION}\n",
                    1,
                )
                self.assertIn(
                    f"{PLATFORM_STAGE} declares {TITLE_LABEL_KEY} after "
                    f"{VERSION_ARG_INSTRUCTION!r}",
                    problems(changed),
                )

    def test_missing_version_arg_is_caught(self) -> None:
        changed = self._changed(f"{VERSION_ARG_INSTRUCTION}\n", "")
        self.assertIn(
            f"{PLATFORM_STAGE} does not declare {VERSION_ARG_INSTRUCTION!r}",
            problems(changed),
        )

    def test_multi_key_and_unrelated_labels_are_accepted(self) -> None:
        changed = self._changed(
            TITLE_LABEL_INSTRUCTION,
            f'{TITLE_LABEL_INSTRUCTION} \\\n'
            '    org.opencontainers.image.vendor="kube-agents"\n'
            'LABEL org.opencontainers.image.description="sets org.opencontainers.image.title"',
        )
        self.assertEqual([], problems(changed))


if __name__ == "__main__":
    unittest.main()
