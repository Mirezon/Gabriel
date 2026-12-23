"""Offline dashboard tests without Telegram credentials or a running client."""

import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch


def load_manager():
    package = ModuleType("dashboard_test")
    package.loader = SimpleNamespace(Module=object, tds=lambda cls: cls, command=lambda: lambda f: f)
    package.utils = SimpleNamespace(get_args_raw=lambda msg: msg.args, answer=AsyncMock())
    path = Path(__file__).resolve().parents[1] / "elys/modules/gabriel_manager.py"
    spec = spec_from_file_location("dashboard_test.modules.gabriel_manager", path)
    module = module_from_spec(spec)
    with patch.dict(sys.modules, {"dashboard_test": package}):
        spec.loader.exec_module(module)
    return module.GabrielManagerMod()


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.manager = m = load_manager()
        m._client = SimpleNamespace(tg_id=1)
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
