"""Exercise the actual updater with a temporary data root and no Telegram connection."""
import importlib.util
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch


class MenuTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        import asyncio

        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        cls.addClassCleanup(loop.close)
        with patch.object(sys, "argv", ["gabriel", "--no-auth", "--data-root", cls.tmp.name]):
            from elys import main, loader  # initialize the module registry
            spec = importlib.util.find_spec("elys.modules.updater")
            updater = importlib.util.module_from_spec(spec)
            # Exercise the poller directly without registering a background task.
            with patch.object(loader, "loop", return_value=lambda func: NS(func=func)):
                spec.loader.exec_module(updater)
        cls.u = updater

    async def asyncSetUp(self):
        u = self.u
        self.enterContext(patch.object(u, "NO_GIT", False))
        self.answer = self.enterContext(patch.object(u.utils, "answer", new_callable=AsyncMock))
        self.apply = self.enterContext(patch.object(u.update_git, "apply", return_value=False))
        self.mod = u.UpdaterMod()
        self.mod.tg_id = 123
        self.mod._client = NS(elys_me=NS(premium=True), send_message=AsyncMock())
        self.mod.inline = NS(
            init_complete=True, form=AsyncMock(return_value=True), bot_username="test_bot",
            bot=NS(send_message=AsyncMock()), generate_markup=Mock(),
        )
        self.mod.strings = {"downloading": "Downloading"}
        self.mod.restart_common = AsyncMock()
        self.mod.get_prefix = lambda: "."
        self.mod.get = Mock(return_value=False)
        self.mod.set = Mock()
        self.state = u.update_git.Preview(
            "master", "a" * 40, "b" * 40, ("Fix <tag> & quote",), 1, False, True
        )
        self.mod._preview = Mock(return_value=self.state)
        self.message = NS(raw_text=".update -f")

    async def test_confirmation_is_required_even_with_force_flag(self):
        await self.mod.update(self.message)
        self.apply.assert_not_called()
        form = self.mod.inline.form.await_args.kwargs
        self.assertTrue(form["force_me"])
        self.assertIn("&lt;tag&gt; &amp;", form["text"])
        self.assertIn("5285212172626998728", form["text"])
        button = form["reply_markup"][0][0]
        self.assertEqual(form["reply_markup"][-1][-1]["action"], "close")
        await button["callback"](NS(sender_id=456), *button["args"])
        self.apply.assert_not_called()
        await button["callback"](NS(sender_id=123), *button["args"])
        self.assertEqual(self.apply.call_args.args[1:], self.state[:3])
        self.mod.restart_common.assert_awaited_once()

    async def test_no_fallback_install(self):
        self.mod.inline.init_complete = False
        await self.mod.update(self.message)
        self.mod.inline.init_complete = True
        self.mod.inline.form.return_value = False
        await self.mod.update(self.message)
        self.mod.inline.form.side_effect = RuntimeError("offline")
        with self.assertLogs(self.u.logger, level="ERROR"):
            await self.mod.update(self.message)
        self.assertEqual(self.answer.await_count, 3)
        self.apply.assert_not_called()
        self.mod.restart_common.assert_not_awaited()

    async def test_stale_approval_does_not_retry_or_restart(self):
        self.apply.side_effect = self.u.update_git.UpdateError("changed")
        await self.mod.inline_update(NS(sender_id=123), *self.state[:3])
        self.apply.assert_called_once()
        self.mod.restart_common.assert_not_awaited()

    async def test_no_install_button_when_dirty_or_current(self):
        for state in (self.state._replace(dirty=True), self.state._replace(count=0)):
            buttons = self.mod._menu_buttons(state)
            self.assertFalse(any(b.get("callback") == self.mod.inline_update for row in buttons for b in row))

    async def test_automatic_install_only_for_clean_patch_updates(self):
        self.mod.config["autoupdate"] = True
        self.mod._install = AsyncMock()
        for state in (self.state._replace(small=False), self.state._replace(dirty=True), self.state):
            self.mod._preview.return_value = state
            self.mod._last_git_fetch = -100000
            self.mod._notified = None
            await self.mod.poller.func(self.mod)
        self.assertEqual(self.mod.inline.bot.send_message.await_count, 2)
        self.mod._install.assert_awaited_once()
