"""Offline dashboard tests without Telegram credentials or a running client."""

import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch


def load_manager(logo_id="", module_id=""):
    package = ModuleType("dashboard_test")
    package.loader = SimpleNamespace(Module=object, tds=lambda cls: cls, command=lambda: lambda f: f)
    package.utils = SimpleNamespace(get_args_raw=lambda msg: msg.args, answer=AsyncMock())
    registry = {
        f"gabriel_{name}": (emoji_id, fallback)
        for name, emoji_id, fallback in (
            ("logo", logo_id, "🪽"), ("star", "", "⭐"), ("module", module_id, "🧩"),
            ("search", "", "🔍"), ("settings", "", "⚙️"), ("download", "", "📥"),
            ("success", "", "✅"), ("warning", "", "⚠️"), ("error", "", "❌"),
        )
    }

    def get_emoji(name, *, use_custom=True):
        emoji_id, fallback = registry[name]
        if use_custom and emoji_id:
            return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'
        return fallback

    package.emojis = SimpleNamespace(EMOJI_REGISTRY=registry, get_emoji=get_emoji)
    path = Path(__file__).resolve().parents[1] / "elys/modules/gabriel_manager.py"
    spec = spec_from_file_location("dashboard_test.modules.gabriel_manager", path)
    module = module_from_spec(spec)
    with patch.dict(sys.modules, {"dashboard_test": package}):
        spec.loader.exec_module(module)
    return module.GabrielManagerMod()


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.manager = m = load_manager()
        m._client = SimpleNamespace(tg_id=1, elys_me=SimpleNamespace(premium=True))
        m.inline = Mock(form=AsyncMock())
        m.get_prefix = lambda: "!"
        self.mods = [type(f"Mod{i}", (), {})() for i in range(8)]
        for i, mod in enumerate(self.mods):
            mod.__origin__ = "<core>" if not i else "<file>"
            mod.name = f"Demo {i}"
            mod.commands = {f"command{i}": None}
        m.allmodules = SimpleNamespace(modules=self.mods)
        self.store = {}
        helper = SimpleNamespace(get=self.store.get, set=self.store.__setitem__)
        self.loader = Mock(unload_module=AsyncMock(return_value="OK"))
        self.config = Mock(inline__configure=AsyncMock())
        services = {"Help": helper, "LoaderMod": self.loader, "ElysConfigMod": self.config}
        m.lookup = lambda k: services.get(k) or next((x for x in self.mods if type(x).__name__ == k), None)
        self.call = Mock(sender_id=1, edit=AsyncMock(), answer=AsyncMock())

    async def press(self, action, mod):
        await self.manager._handle(self.call, action, "all", 0, "", mod)

    def test_catalog_emoji(self):
        text, rows = self.manager._catalog()
        self.assertTrue(text.startswith("🪽 "))
        self.assertTrue(rows[2][0]["text"].startswith("🧩 "))
        self.assertNotIn("emoji_id", rows[2][0])

        manager = load_manager(logo_id="123", module_id="456")
        manager._client = self.manager._client
        manager.lookup = self.manager.lookup
        manager.allmodules = self.manager.allmodules
        manager.get_prefix = self.manager.get_prefix
        text, rows = manager._catalog()
        self.assertTrue(text.startswith('<tg-emoji emoji-id="123">🪽</tg-emoji> '))
        self.assertEqual(rows[2][0]["emoji_id"], "456")
        self.assertTrue(rows[2][0]["text"].startswith("Demo 1"))

        manager._client.elys_me.premium = False
        text, rows = manager._catalog()
        self.assertTrue(text.startswith("🪽 "))
        self.assertNotIn("emoji_id", rows[2][0])

    async def test_saved_messages(self):
        for sender, chat in [(2, 1), (1, 3)]:
            await self.manager.gmods(Mock(sender_id=sender, chat_id=chat, args=""))
        self.manager.inline.form.assert_not_awaited()
        await self.manager.gmods(Mock(sender_id=1, chat_id=1, args=""))
        self.assertTrue(self.manager.inline.form.await_args.kwargs["force_me"])

    async def test_search_navigation_and_card(self):
        text, rows = self.manager._catalog(page=99)
        self.assertIn("2/2", text)
        self.assertEqual(len(rows[1:-2]), 2)
        text, rows = self.manager._catalog(query="COMMAND4")
        button = rows[1][0]
        await button["callback"](self.call, *button["args"])
        self.assertIn("!command4", self.call.edit.await_args.args[0])
        self.assertIn("&lt;x&gt;", self.manager._catalog(query="<x>")[0])

    async def test_visibility(self):
        await self.press("hide", self.mods[1])
        self.assertEqual(self.store["hide"], ["Mod1"])
        self.assertIn("Demo 1", self.manager._catalog("hidden")[1][1][0]["text"])
        await self.press("show", self.mods[1])
        self.assertEqual(self.store["hide"], [])

    async def test_protection(self):
        await self.press("remove", self.mods[0])
        outdated = self.mods.pop()
        await self.press("remove", outdated)
        self.mods[3].name = "Mod1"
        await self.press("remove", self.mods[1])
        self.call.sender_id = 2
        await self.press("remove", self.mods[2])
        self.loader.unload_module.assert_not_awaited()
        self.assertEqual(self.call.answer.await_count, 4)

    async def test_confirm_then_remove(self):
        target = self.mods[1]
        await self.press("confirm", target)
        self.loader.unload_module.assert_not_awaited()
        button = self.call.edit.await_args.kwargs["reply_markup"][0][1]
        self.loader.unload_module.side_effect = lambda key: self.mods.remove(target) or "OK"
        await button["callback"](self.call, *button["args"])
        self.loader.unload_module.assert_awaited_once_with("Mod1")
        self.assertNotIn(target, self.mods)

    async def test_config(self):
        await self.press("config", self.mods[2])
        self.config.inline__configure.assert_awaited_once_with(self.call, "Mod2", obj_type=False)

    def setup_catalog(self):
        self.repo = "https://example.org/main"
        self.url = self.repo + "/Demo.py"
        self.loader.config = {"MODULES_REPO": self.repo, "ADDITIONAL_REPOS": [], "basic_auth": None}
        self.loader._check_pass = AsyncMock(return_value=False)
        self.loader.fully_loaded = True
        self.loader.load_module = AsyncMock(return_value=True)
        self.manager.allmodules.secure_boot = False
        self.manager.lookup("Help")._parse_module_preview = Mock(return_value={
            "doc": "<demo>", "name": "Demo", "commands": [{"name": "test"}]
        })
        self.files = {self.repo + "/full.txt": "Demo\nDemo\n../other\nBeta", self.url: "source"}
        self.manager._read_url = lambda url, auth: self.files[url]
        self.state = ("all", 0, "")

    async def click(self, label):
        rows = self.call.edit.await_args.kwargs["reply_markup"]
        button = next(b for row in rows for b in row if b["text"] == label)
        await button["callback"](self.call, *button["args"])

    async def preview(self):
        await self.manager._market(self.call, "browse", self.state)
        await self.click("🧩 Demo")

    async def test_catalog_search_and_install(self):
        self.setup_catalog()
        await self.manager._market(self.call, "browse", self.state)
        self.assertIn("Модулей · 2", self.call.edit.await_args.args[0])
        search = self.call.edit.await_args.kwargs["reply_markup"][0][0]
        await search["handler"](self.call, "DEm", *search["args"])
        self.assertIn("Модулей · 1", self.call.edit.await_args.args[0])
        await self.click("🧩 Demo")
        text = self.call.edit.await_args.args[0]
        self.assertIn("&lt;demo&gt;", text)
        self.assertIn("!test", text)
        self.loader.load_module.assert_not_awaited()
        await self.click("📥 Подтвердить установку")
        self.loader.load_module.assert_awaited_once_with(
            "source", None, self.url, self.url, _raise_install_errors=True
        )
        self.loader.update_modules_in_db.assert_called_once()

    async def test_changed_source(self):
        self.setup_catalog()
        await self.preview()
        self.files[self.url] = "changed"
        await self.click("📥 Подтвердить установку")
        self.loader.load_module.assert_not_awaited()
        self.assertIn("Код изменился", self.call.edit.await_args.args[0])

    async def test_repeated_install(self):
        self.setup_catalog()
        await self.preview()
        self.manager._installing = True
        await self.click("📥 Подтвердить установку")
        self.call.answer.assert_awaited_once()
        self.manager._installing = False
        self.mods[1].__origin__ = self.url
        await self.click("📥 Подтвердить установку")
        self.loader.load_module.assert_not_awaited()

    async def test_loader_restrictions(self):
        self.setup_catalog()
        await self.preview()
        self.call.sender_id = 2
        await self.click("📥 Подтвердить установку")
        self.call.sender_id = 1
        self.loader._check_pass.return_value = True
        await self.click("📥 Подтвердить установку")
        self.loader._check_pass.return_value = False
        self.manager.allmodules.secure_boot = True
        await self.click("📥 Подтвердить установку")
        self.loader.load_module.assert_not_awaited()

    async def test_unavailable_source(self):
        self.setup_catalog()
        self.loader.config["ADDITIONAL_REPOS"] = ["https://unavailable.example"]
        await self.manager._market(self.call, "browse", self.state)
        self.assertIn("Недоступно источников · 1", self.call.edit.await_args.args[0])
        with self.assertLogs(level="WARNING"):
            await self.click("🧩 Beta")
        self.loader.load_module.assert_not_awaited()
        await self.click("‹ Каталог")
        self.assertIn("Модулей · 2", self.call.edit.await_args.args[0])

    async def test_loader_failure(self):
        self.setup_catalog()
        await self.preview()
        self.loader.load_module.return_value = False
        await self.click("📥 Подтвердить установку")
        self.loader.update_modules_in_db.assert_not_called()
        self.assertFalse(self.manager._installing)
