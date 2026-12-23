"""Gabriel's owner-only module dashboard."""

import logging
from html import escape

from .. import loader, utils

logger = logging.getLogger(__name__)
PAGE_SIZE = 6


@loader.tds
class GabrielManagerMod(loader.Module):
    """Управление модулями Gabriel."""

    strings = {"name": "GabrielManager"}

    @staticmethod
    def _name(mod):
        return getattr(mod, "name", None) or type(mod).__name__

    @staticmethod
    def _core(mod):
        return getattr(mod, "__origin__", "<core").startswith("<core")

    def _button(self, label, action, *args):
        return {"text": label, "callback": self._handle, "args": (action, *args)}

    def _catalog(self, group="all", page=0, query=""):
        hidden = self.lookup("Help").get("hide", [])
        items = []
        for mod in self.allmodules.modules:
            key = type(mod).__name__
            if group == "hidden" and key not in hidden:
                continue
            if group in ("core", "extra") and self._core(mod) != (group == "core"):
                continue
            terms = [key, self._name(mod), *getattr(mod, "commands", {})]
            if any(query.casefold() in term.casefold() for term in terms):
                items.append(mod)

        items.sort(key=lambda m: self._name(m).casefold())
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = max(0, min(page, pages - 1))
        prefix = escape(self.get_prefix())
        text = (
            f"✦ <b>Gabriel · Модули</b>   {page + 1}/{pages}\n"
            f"Найдено <b>{len(items)}</b> из {len(self.allmodules.modules)}\n"
            f"Поиск по названию или команде · <code>{prefix}gmods info</code>"
        )
        if query:
            text += f"\nЗапрос · <code>{escape(query)}</code>"
        if not items:
            text += "\n\nВ этом разделе нет модулей."

        tabs = [("all", "Все"), ("core", "Ядро"), ("extra", "Внешние"), ("hidden", "Скрытые")]
        buttons = [[
            self._button(("• " if group == k else "") + label, "list", k, 0, query)
            for k, label in tabs
        ]]
        start = page * PAGE_SIZE
        for mod in items[start:start + PAGE_SIZE]:
            key = type(mod).__name__
            mark = "◌" if key in hidden else "◆" if self._core(mod) else "◇"
            label = f"{mark} {self._name(mod)[:36]} · {len(getattr(mod, 'commands', {}))}"
            buttons.append([self._button(label, "view", group, page, query, mod)])
        nav = [
            self._button(label, "list", group, target, query)
            for label, target in (("‹ Назад", page - 1), ("Далее ›", page + 1))
            if 0 <= target < pages
        ]
        if nav:
            buttons.append(nav)
        actions = [self._button("＋ Установка", "install", group, page, query)]
        if query:
            actions.append(self._button("Сбросить", "list", "all", 0, ""))
        actions.append({"text": "Закрыть", "action": "close"})
        buttons.append(actions)
        return text, buttons

    @loader.command()
    async def gmods(self, message):
        """[поиск] — открыть менеджер модулей Gabriel в Избранном."""
        if message.sender_id != self._client.tg_id:
            return
        if message.chat_id != self._client.tg_id:
            await utils.answer(message, "Откройте менеджер в «Избранном».")
            return
        query = (utils.get_args_raw(message) or "").strip()[:64]
        text, buttons = self._catalog(query=query)
        await self.inline.form(text, message=message, reply_markup=buttons, force_me=True)

    def _card(self, mod, state):
        key = type(mod).__name__
        hidden = key in self.lookup("Help").get("hide", [])
        core = self._core(mod)
        prefix = escape(self.get_prefix())
        commands = sorted(getattr(mod, "commands", {}))
        text = (
            f"✦ <b>Gabriel · {escape(self._name(mod)[:80])}</b>\n"
            f"{'Встроенный' if core else 'Внешний'} · "
            f"{'скрыт' if hidden else 'виден'} в <code>{prefix}help</code>\n\n"
            f"<b>Команды · {len(commands)}</b>\n"
        )
        text += "  ".join(f"<code>{prefix}{escape(c[:40])}</code>" for c in commands[:16]) or "—"
        text += f"\n\nПодробно · <code>{prefix}help {escape(key)}</code>"
        rows = [[self._button("Показать в справке" if hidden else "Скрыть из справки",
                              "show" if hidden else "hide", *state, mod)]]
        if getattr(mod, "config", None):
            rows.append([self._button("⚙ Настройки", "config", *state, mod)])
        if not core:
            rows.append([self._button("Удалить…", "confirm", *state, mod)])
        rows.append([self._button("‹ К списку", "list", *state)])
        return text, rows

    async def _handle(self, call, action, group, page, query, mod=None):
        if call.sender_id != self._client.tg_id:
            return await call.answer("Только для владельца.", show_alert=True)
        state = (group, page, query)
        if action == "list":
            text, buttons = self._catalog(*state)
        elif action == "install":
            prefix = escape(self.get_prefix())
            text = (
                "✦ <b>Gabriel · Установка</b>\n\n"
                f"Каталог репозиториев · <code>{prefix}dlmod</code>\n"
                f"Предпросмотр модуля · <code>{prefix}help URL</code>\n"
                f"Установка по имени · <code>{prefix}dlmod имя</code>\n"
                f"Ответом на файл .py · <code>{prefix}loadmod</code>\n\n"
                "Модуль получает доступ к аккаунту. Проверяйте источник и код перед установкой."
            )
            buttons = [[self._button("‹ К списку", "list", *state)]]
        else:
            key = type(mod).__name__
            matches = [
                m for m in self.allmodules.modules
                if key.lower() in (type(m).__name__.lower(), self._name(m).lower())
            ]
            if len(matches) != 1 or matches[0] is not mod or self.lookup(key) is not mod:
                return await call.answer("Список изменился. Откройте менеджер заново.", show_alert=True)
            if action in ("confirm", "remove"):
                if self._core(mod):
                    return await call.answer("Модуль ядра защищён.", show_alert=True)
                if action == "confirm":
                    text = (
                        f"Удалить <b>{escape(self._name(mod))}</b>?\n\n"
                        "Gabriel выгрузит модуль и удалит его локальную копию. "
                        "Для возврата потребуется повторная установка."
                    )
                    buttons = [[self._button("Отмена", "view", *state, mod),
                                self._button("Удалить", "remove", *state, mod)]]
                else:
                    try:
                        result = await self.lookup("LoaderMod").unload_module(key)
                    except Exception:
                        logger.exception("Could not unload %s", key)
                        return await call.answer("Ошибка выгрузки. Проверьте журнал.", show_alert=True)
                    if not any(m is mod for m in self.allmodules.modules):
                        helper = self.lookup("Help")
                        helper.set("hide", [n for n in helper.get("hide", []) if n != key])
                    text, buttons = self._catalog(*state)
                    text = f"{result}\n\n{text}"
            elif action == "config":
                return await self.lookup("ElysConfigMod").inline__configure(
                    call, key, obj_type=self._core(mod)
                )
            else:
                if action in ("hide", "show"):
                    help_mod = self.lookup("Help")
                    hidden = [name for name in help_mod.get("hide", []) if name != key]
                    if action == "hide":
                        hidden.append(key)
                    help_mod.set("hide", hidden)
                text, buttons = self._card(mod, state)
        await call.edit(text, reply_markup=buttons)
