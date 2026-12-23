"""Gabriel's owner-only module dashboard."""

import asyncio
import logging
from hashlib import sha256
from time import monotonic
from urllib.parse import quote, urlsplit
from html import escape

from .. import emojis, loader, utils

logger = logging.getLogger(__name__)
PAGE_SIZE = 6


@loader.tds
class GabrielManagerMod(loader.Module):
    """Управление модулями Gabriel."""

    strings = {"name": "GabrielManager"}

    def _emoji(self, name, *, use_custom=True):
        return emojis.get_emoji(f"gabriel_{name}", use_custom=use_custom and self._client.elys_me.premium)


    def _button_label(self, label, icon):
        if not icon:
            return {"text": label}
        emoji_id, fallback = emojis.EMOJI_REGISTRY.get(f"gabriel_{icon}", ("", ""))
        if emoji_id and self._client.elys_me.premium:
            return {"text": label, "emoji_id": emoji_id}
        return {"text": f"{fallback} {label}" if fallback else label}

    @staticmethod
    def _name(mod):
        return getattr(mod, "name", None) or type(mod).__name__

    @staticmethod
    def _core(mod):
        return getattr(mod, "__origin__", "<core").startswith("<core")

    def _button(self, label, action, *args, icon=None):
        return {**self._button_label(label, icon), "callback": self._handle, "args": (action, *args)}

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
            f"{self._emoji('logo')} <b>Gabriel · Модули</b>   {page + 1}/{pages}\n"
            f"Найдено <b>{len(items)}</b> из {len(self.allmodules.modules)}\n"
            f"{self._emoji('search')} Поиск по названию или команде · <code>{prefix}gmods info</code>"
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
            mark = "◌ " if key in hidden else ""
            label = f"{mark}{self._name(mod)[:36]} · {len(getattr(mod, 'commands', {}))}"
            icon = "star" if self._core(mod) else "module"
            buttons.append([self._button(label, "view", group, page, query, mod, icon=icon)])
        nav = [
            self._button(label, "list", group, target, query)
            for label, target in (("‹ Назад", page - 1), ("Далее ›", page + 1))
            if 0 <= target < pages
        ]
        if nav:
            buttons.append(nav)
        actions = [self._button("Каталог", "install", group, page, query, icon="download")]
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
            await utils.answer(message, f"{self._emoji('warning')} Откройте менеджер в «Избранном».")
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
            f"{self._emoji('module')} <b>Gabriel · {escape(self._name(mod)[:80])}</b>\n"
            f"{'Встроенный' if core else 'Внешний'} · "
            f"{'скрыт' if hidden else 'виден'} в <code>{prefix}help</code>\n\n"
            f"<b>Команды · {len(commands)}</b>\n"
        )
        text += "  ".join(f"<code>{prefix}{escape(c[:40])}</code>" for c in commands[:16]) or "—"
        text += f"\n\nПодробно · <code>{prefix}help {escape(self._name(mod))}</code>"
        rows = [[self._button("Показать в справке" if hidden else "Скрыть из справки",
                              "show" if hidden else "hide", *state, mod)]]
        if getattr(mod, "config", None):
            rows.append([self._button("Настройки", "config", *state, mod, icon="settings")])
        if not core:
            rows.append([self._button("Удалить…", "confirm", *state, mod)])
        rows.append([self._button("‹ К списку", "list", *state)])
        return text, rows

    def _installed(self):
        return {getattr(m, "__origin__", "") for m in self.allmodules.modules}

    @staticmethod
    def _read_url(url, auth):
        # Only read data here. Loading Python is a separate, confirmed operation.
        import requests

        credentials = tuple(auth.split(":", 1)) if auth else None
        with requests.get(url, auth=credentials, stream=True, timeout=12, allow_redirects=False) as response:
            if response.status_code != 200:
                raise ValueError("Source unavailable")
            data = response.raw.read(2_000_001, decode_content=True)
            if len(data) > 2_000_000:
                raise ValueError("File too large")
            return data.decode("utf-8-sig")

    async def _index(self, refresh=False):
        config = self.lookup("LoaderMod").config
        repos = tuple(dict.fromkeys(r.rstrip("/") for r in
                                    [config["MODULES_REPO"], *config["ADDITIONAL_REPOS"]]))
        cache = getattr(self, "_index_cache", None)
        if not refresh and cache and cache[0] == repos and cache[1] > monotonic():
            return cache[2]

        async def read(repo):
            parsed = urlsplit(repo)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                    or parsed.password or parsed.query or parsed.fragment):
                raise ValueError("Expected HTTPS repository")
            auth = config["basic_auth"] if repo == repos[0] else None
            raw = await asyncio.to_thread(self._read_url, repo + "/full.txt", auth)
            return {
                f"{repo}/{quote(name, safe='/+-_')}.py": (name, repo)
                for line in raw.splitlines()
                if (name := line.strip()) and not name.startswith("#")
                and not any(part in ("", ".", "..") for part in name.split("/"))
                and "\\" not in name
            }

        results = await asyncio.gather(*(read(r) for r in repos), return_exceptions=True)
        entries = {}
        errors = 0
        for result in results:
            if isinstance(result, Exception):
                errors += 1
            else:
                entries.update(result)
        self._index_cache = (repos, monotonic() + (30 if errors else 300), (entries, errors))
        return entries, errors

    async def _search(self, call, query, state):
        await self._market(call, "browse", state, query.strip()[:64])

    def _market_button(self, label, *args, icon=None):
        return {**self._button_label(label, icon), "callback": self._market, "args": args}

    async def _market(self, call, action, state, query="", page=0, url="", fingerprint=""):
        if call.sender_id != self._client.tg_id:
            return await call.answer("Только для владельца.", show_alert=True)
        loader_mod = self.lookup("LoaderMod")
        if not loader_mod:
            return await call.answer(
                f"{self._emoji('error', use_custom=False)} Загрузчик недоступен.", show_alert=True
            )
        if await loader_mod._check_pass(call):
            return
        button = self._market_button
        back = button("‹ Каталог", "browse", state, query, page)
        if action in ("browse", "refresh"):
            entries, errors = await self._index(action == "refresh")
            urls = sorted(
                (u for u, (name, _) in entries.items() if query.casefold() in name.casefold()),
                key=lambda u: entries[u][0].casefold(),
            )
            pages = max(1, (len(urls) + PAGE_SIZE - 1) // PAGE_SIZE)
            page = max(0, min(page, pages - 1))
            text = f"{self._emoji('logo')} <b>Gabriel · Каталог</b>   {page + 1}/{pages}\nМодулей · {len(urls)}"
            if query:
                text += f"\n{self._emoji('search')} Поиск · <code>{escape(query)}</code>"
            if errors:
                text += f"\n{self._emoji('warning')} Недоступно источников · {errors}. Поддерживается HTTPS."
            if not urls:
                text += "\nНет результатов. Измените запрос или обновите список."
            installed = self._installed()
            rows = [[{**self._button_label("Поиск", "search"), "input": "Название модуля", "handler": self._search,
                      "args": (state,)}, button("Обновить", "refresh", state, query, page)]]
            if query:
                rows[0].append(button("Сбросить", "browse", state))
            for link in urls[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
                icon = "success" if link in installed else "module"
                rows.append([button(entries[link][0][:50], "preview", state, query, page, link, icon=icon)])
            nav = [button(label, "browse", state, query, target)
                   for label, target in (("‹ Назад", page - 1), ("Далее ›", page + 1))
                   if 0 <= target < pages]
            if nav:
                rows.append(nav)
            rows.append([self._button("‹ Мои модули", "list", *state)])
            return await call.edit(text, reply_markup=rows)

        entries, _ = await self._index()
        if url not in entries:
            return await call.edit(
                f"{self._emoji('warning')} Источник изменился. Обновите каталог.", reply_markup=[[back]]
            )
        name, repo = entries[url]
        if action == "install":
            if getattr(self, "_installing", False):
                return await call.answer("Установка уже выполняется.", show_alert=True)
            self._installing = True
        try:
            auth = (loader_mod.config["basic_auth"]
                    if repo == loader_mod.config["MODULES_REPO"].rstrip("/") else None)
            code = await asyncio.to_thread(self._read_url, url, auth)
            digest = sha256(code.encode()).hexdigest()
            if action == "preview":
                meta = await asyncio.to_thread(self.lookup("Help")._parse_module_preview, code, name)
                doc = meta["doc"] or "Автор не добавил описание."
                commands = "  ".join(self.get_prefix() + c["name"] for c in meta["commands"][:12])
                text = (
                    f"{self._emoji('module')} <b>{escape(str(meta['name'])[:80])}</b>\n{escape(str(doc)[:700])}\n\n"
                    f"Команды · <code>{escape(commands[:350]) or '—'}</code>\n"
                    f"Источник · <code>{escape(repo[:250])}</code>\n"
                    f"Файл · <code>{escape(name[:120])}.py</code>"
                )
                rows = [[{"text": "Исходный код", "url": url}]]
                if url in self._installed():
                    text += f"\n{self._emoji('success')} Уже установлен"
                else:
                    text += f"\n\n{self._emoji('warning')} Модуль получит доступ к аккаунту. Устанавливайте только проверенный код."
                    rows.append([button("Подтвердить установку", "install", state, query, page, url, digest, icon="download")])
                return await call.edit(text, reply_markup=[*rows, [back]])

            if action != "install" or fingerprint != digest:
                text = f"{self._emoji('warning')} Код изменился. Откройте карточку заново."
            elif url in self._installed():
                text = f"{self._emoji('success')} Этот модуль уже установлен."
            elif not loader_mod.fully_loaded or self.allmodules.secure_boot:
                text = f"{self._emoji('warning')} Дождитесь полной загрузки Gabriel в обычном режиме."
            else:
                await call.edit(f"{self._emoji('download')} Устанавливаю <b>{escape(name)}</b>…")
                ok = await loader_mod.load_module(code, None, url, url, _raise_install_errors=True)
                if ok:
                    loader_mod.update_modules_in_db()
                    text = f"{self._emoji('success')} <b>{escape(name)}</b> установлен."
                else:
                    text = f"{self._emoji('error')} Загрузчик не завершил установку. Проверьте журнал."
        except Exception:
            logger.warning("Gabriel catalog operation failed", exc_info=True)
            text = ("Ошибка установки. Проверьте журнал и список модулей."
                    if action == "install" else "Не удалось получить описание. Проверьте источник.")
            text = f"{self._emoji('error')} {text}"
        finally:
            if action == "install":
                self._installing = False
        await call.edit(text, reply_markup=[[back], [self._button("Мои модули", "list", *state)]])

    async def _handle(self, call, action, group, page, query, mod=None):
        if call.sender_id != self._client.tg_id:
            return await call.answer("Только для владельца.", show_alert=True)
        state = (group, page, query)
        if action == "list":
            text, buttons = self._catalog(*state)
        elif action == "install":
            return await self._market(call, "browse", state)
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
                        f"{self._emoji('warning')} Удалить <b>{escape(self._name(mod))}</b>?\n\n"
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
