"""The platform agent image declares its OCI title label.

    python3 -m unittest discover -s tests -p 'test_platform_image_label.py'

The `platform` stage in deploy/docker/Dockerfile sets
`LABEL org.opencontainers.image.title="platform-agent"` so registry listings
and image inspections identify the image.

These tests read the Dockerfile as instructions (comments dropped, continuation
lines joined) and hold:

- `platform` declares `org.opencontainers.image.title="platform-agent"` once,
  after `USER 10000:10000` and before `ENV KUBE_AGENTS_VERSION=...` (so the
  static metadata instruction stays cached above the per-commit ENV);
- no other stage declares `org.opencontainers.image.title`, and no stage
  outside the allowlisted test-only descendants (`entrypoint-gate-test`)
  inherits from `platform`.

Each check also runs against a mutated copy of the Dockerfile that breaks it,
so a parser that matches nothing cannot pass.
"""

from __future__ import annotations

import re
import shlex
import unittest
from pathlib import Path

from test_agent_image_npm_layers import _stages

_DOCKERFILE = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "Dockerfile"

_PLATFORM_STAGE = "platform"
_ALLOWED_PLATFORM_DESCENDANTS = frozenset({"entrypoint-gate-test"})
_TITLE_KEY = "org.opencontainers.image.title"
_TITLE_VALUE = "platform-agent"
_EXPECTED_LABEL = f'LABEL {_TITLE_KEY}="{_TITLE_VALUE}"'
_USER_INSTRUCTION = "USER 10000:10000"
_VERSION_ENV_PREFIX = "ENV KUBE_AGENTS_VERSION="
_FROM_PARENT_RE = re.compile(
    r"^FROM\s+(?:--platform=\S+\s+)?(\S+)(?:\s+AS\s+\S+)?$",
    re.IGNORECASE,
)
_LABEL_PREFIX_RE = re.compile(r"^LABEL\s+(.+)$", re.IGNORECASE)
_LEGACY_LABEL_MIN_TOKENS = 2


def _label_pairs(instruction: str) -> list[tuple[str, str]]:
    """Parse key/value pairs from a Dockerfile LABEL instruction."""
    match = _LABEL_PREFIX_RE.match(instruction)
    if not match:
        return []
    tokens = shlex.split(match.group(1))
    if not tokens:
        return []
    if "=" not in tokens[0] and len(tokens) >= _LEGACY_LABEL_MIN_TOKENS:
        return [(tokens[0], " ".join(tokens[1:]))]
    pairs: list[tuple[str, str]] = []
    for token in tokens:
        if "=" in token:
            key, value = token.split("=", 1)
            pairs.append((key, value))
    return pairs


def _stage_parent(instructions: list[str]) -> str:
    if not instructions:
        return ""
    match = _FROM_PARENT_RE.match(instructions[0])
    return match.group(1) if match else ""


def _ancestors(stages: dict[str, list[str]], stage_name: str) -> set[str]:
    seen: set[str] = set()
    current = _stage_parent(stages.get(stage_name, []))
    while current and current in stages and current not in seen:
        seen.add(current)
        current = _stage_parent(stages[current])
    return seen


def problems(text: str) -> list[str]:
    found: list[str] = []
    stages = _stages(text)

    platform = stages.get(_PLATFORM_STAGE)
    if not platform:
        return [f"stage {_PLATFORM_STAGE!r} not found in Dockerfile"]

    title_indices: list[tuple[int, str]] = []
    user_index = -1
    version_env_index = -1
    for idx, instruction in enumerate(platform):
        if instruction == _USER_INSTRUCTION:
            user_index = idx
        elif instruction.startswith(_VERSION_ENV_PREFIX):
            version_env_index = idx
        for key, value in _label_pairs(instruction):
            if key == _TITLE_KEY:
                title_indices.append((idx, value))

    if not title_indices:
        found.append(f"{_PLATFORM_STAGE} does not declare {_TITLE_KEY}")
    else:
        if len(title_indices) != 1:
            found.append(f"{_PLATFORM_STAGE} declares {_TITLE_KEY} {len(title_indices)} times, expected 1")
        label_idx, label_value = title_indices[-1]
        if label_value != _TITLE_VALUE:
            found.append(
                f"{_PLATFORM_STAGE} sets {_TITLE_KEY}={label_value!r}, expected {_TITLE_VALUE!r}"
            )
        if user_index < 0 or label_idx <= user_index:
            found.append(f"{_PLATFORM_STAGE} {_TITLE_KEY} must appear after {_USER_INSTRUCTION}")
        if version_env_index >= 0 and label_idx >= version_env_index:
            found.append(
                f"{_PLATFORM_STAGE} {_TITLE_KEY} must appear before {_VERSION_ENV_PREFIX}"
            )

    for stage_name, instructions in stages.items():
        if stage_name == _PLATFORM_STAGE:
            continue
        for instruction in instructions:
            for key, _ in _label_pairs(instruction):
                if key == _TITLE_KEY:
                    found.append(f"non-platform stage {stage_name!r} declares {_TITLE_KEY}")
        if (
            stage_name not in _ALLOWED_PLATFORM_DESCENDANTS
            and _PLATFORM_STAGE in _ancestors(stages, stage_name)
        ):
            found.append(f"stage {stage_name!r} inherits from {_PLATFORM_STAGE!r}")

    return found


class PlatformImageLabelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dockerfile = _DOCKERFILE.read_text(encoding="utf-8")

    def test_platform_stage_sets_oci_title_label(self) -> None:
        self.assertEqual(problems(self.dockerfile), [])

    def test_missing_label_is_caught(self) -> None:
        mutated = self.dockerfile.replace(f"{_EXPECTED_LABEL}\n", "", 1)
        self.assertNotEqual(mutated, self.dockerfile)
        found = problems(mutated)
        self.assertTrue(
            any("does not declare" in item for item in found),
            f"expected missing-label problem, got {found!r}",
        )

    def test_wrong_label_value_is_caught(self) -> None:
        mutated = self.dockerfile.replace(
            _EXPECTED_LABEL,
            f'LABEL {_TITLE_KEY}="wrong-image"',
            1,
        )
        self.assertNotEqual(mutated, self.dockerfile)
        found = problems(mutated)
        self.assertTrue(
            any("wrong-image" in item for item in found),
            f"expected wrong-value problem, got {found!r}",
        )

    def test_label_after_version_env_is_caught(self) -> None:
        mutated = self.dockerfile.replace(f"{_EXPECTED_LABEL}\n", "", 1)
        target = "ENV KUBE_AGENTS_VERSION=${KUBE_AGENTS_VERSION}\n"
        self.assertIn(target, mutated)
        mutated = mutated.replace(target, f"{target}{_EXPECTED_LABEL}\n", 1)
        found = problems(mutated)
        self.assertTrue(
            any("must appear before" in item for item in found),
            f"expected ordering problem, got {found!r}",
        )

    def test_duplicate_label_in_other_stage_is_caught(self) -> None:
        target = "FROM proxy-tools AS credential-proxy\n"
        self.assertIn(target, self.dockerfile)
        mutated = self.dockerfile.replace(target, f"{target}{_EXPECTED_LABEL}\n", 1)
        found = problems(mutated)
        self.assertTrue(
            any("credential-proxy" in item for item in found),
            f"expected duplicate-stage problem, got {found!r}",
        )

    def test_stage_inheriting_platform_is_caught(self) -> None:
        target = "FROM proxy-tools AS credential-proxy\n"
        self.assertIn(target, self.dockerfile)
        mutated = self.dockerfile.replace(target, "FROM platform AS credential-proxy\n", 1)
        found = problems(mutated)
        self.assertTrue(
            any("inherits from" in item for item in found),
            f"expected inheritance problem, got {found!r}",
        )

    def test_new_stage_inheriting_platform_is_caught(self) -> None:
        mutated = self.dockerfile + "\nFROM platform AS unexpected-image\n"
        found = problems(mutated)
        self.assertTrue(
            any("unexpected-image" in item and "inherits from" in item for item in found),
            f"expected inheritance problem for new stage, got {found!r}",
        )


if __name__ == "__main__":
    unittest.main()
