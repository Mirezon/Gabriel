"""Offline checks for Gabriel's built-in UI."""
import re
import unittest
from pathlib import Path

from ruamel.yaml import YAML


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "elys"


def values(data):
    if isinstance(data, dict):
        for item in data.values():
            yield from values(item)
    elif isinstance(data, list):
        for item in data:
            yield from values(item)
    elif isinstance(data, str):
        yield data


class GabrielBrandTests(unittest.TestCase):
    def test_translations(self):
        for path in (APP / "langpacks").glob("*.yml"):
            with self.subTest(locale=path.stem):
                # Old keys are still used by installed modules.
                for text in values(YAML(typ="safe").load(path)):
                    self.assertNotRegex(text, r"(?i)elys|3li5|zavoz")

    def test_current_changelog(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        current = text.split("##")[1].split("\n# ", 1)[0]
        self.assertIn("Gabriel", current)
        self.assertNotRegex(current, r"(?i)elys|zavoz")

    def test_custom_emoji_sources(self):
        registry = YAML(typ="safe").load(APP / "emojis.yml")
        approved = {item["id"] for item in registry["gabriel"].values()}
        for name in ("flash_ping", "clock_uptime"):
            approved.add(registry["system"][name]["id"])
        for section in registry.values():
            for name, item in section.items():
                if "id" in item:
                    self.assertIn(item["id"], approved, name)
        icons = APP / "mcub_compat/_vendor/langpacks/icons/material.yaml"
        for text in values(YAML(typ="safe").load(icons)):
            for emoji_id in re.findall(r"\[(\d+)\]\(", text):
                self.assertIn(emoji_id, approved)
