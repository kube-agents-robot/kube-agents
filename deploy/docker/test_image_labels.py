"""Unit tests for OCI image labels in deploy/docker/Dockerfile.

Run: python3 -m unittest deploy/docker/test_image_labels.py
"""

from pathlib import Path
import re
import shlex
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = REPO_ROOT / "deploy" / "docker" / "Dockerfile"
PLATFORM_STAGE = "platform"
TITLE_LABEL_KEY = "org.opencontainers.image.title"
TITLE_LABEL_VALUE = "platform-agent"
FROM_STAGE_RE = re.compile(
    r"^FROM\s+.*\s+AS\s+(\S+)\s*$", re.IGNORECASE | re.MULTILINE
)


def parse_stages(dockerfile_text: str) -> list[tuple[str, str]]:
    """Return (stage_name, stage_body) pairs in declaration order."""
    parts = FROM_STAGE_RE.split(dockerfile_text)
    return list(zip(parts[1::2], parts[2::2]))


def joined_instructions(stage_text: str) -> list[str]:
    """Return Dockerfile instructions with line continuations joined."""
    instructions = []
    current = []
    for raw_line in stage_text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.endswith("\\"):
            current.append(stripped[:-1].rstrip())
            continue
        current.append(stripped)
        instructions.append(" ".join(current))
        current = []
    if current:
        instructions.append(" ".join(current))
    return instructions


def stage_labels(stage_text: str) -> dict[str, str]:
    """Extract LABEL key/value pairs declared in a Dockerfile stage."""
    labels: dict[str, str] = {}
    for instruction in joined_instructions(stage_text):
        parts = instruction.split(None, 1)
        if len(parts) != 2 or parts[0].upper() != "LABEL":
            continue
        arg = parts[1].strip()
        tokens = shlex.split(arg)
        if tokens and "=" in tokens[0]:
            for token in tokens:
                if "=" in token:
                    key, value = token.split("=", 1)
                    labels[key] = value
        elif len(tokens) >= 2:
            labels[tokens[0]] = " ".join(tokens[1:])
    return labels


class PlatformImageLabelsTest(unittest.TestCase):
    """Verify the platform stage carries the OCI title label."""

    def setUp(self) -> None:
        self.stages = parse_stages(DOCKERFILE.read_text(encoding="utf-8"))

    def test_platform_stage_declares_oci_title_label(self) -> None:
        stage_map = dict(self.stages)
        self.assertIn(PLATFORM_STAGE, stage_map)
        labels = stage_labels(stage_map[PLATFORM_STAGE])
        self.assertEqual(labels.get(TITLE_LABEL_KEY), TITLE_LABEL_VALUE)

    def test_earlier_stages_do_not_declare_oci_title_label(self) -> None:
        for name, body in self.stages:
            if name == PLATFORM_STAGE:
                break
            labels = stage_labels(body)
            self.assertNotIn(
                TITLE_LABEL_KEY,
                labels,
                f"stage {name!r} should not declare {TITLE_LABEL_KEY}",
            )


if __name__ == "__main__":
    unittest.main()
