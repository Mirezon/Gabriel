# ©️ Dan Gazizullin, 2021-2023
# This file is a part of Hikka Userbot
# 🌐 https://github.com/hikariatama/Hikka
# You can redistribute it and/or modify it under the terms of the GNU AGPLv3
# 🔑 https://www.gnu.org/licenses/agpl-3.0.html

# ©️ Codrago, 2024-2030
# This file is a part of Heroku Userbot
# 🌐 https://github.com/coddrago/Heroku
# You can redistribute it and/or modify it under the terms of the GNU AGPLv3
# 🔑 https://www.gnu.org/licenses/agpl-3.0.html

# ©️ ZavozDevs, 2026-2030
# This file is a part of Elys Userbot
# 🌐 https://github.com/ZavozDevs/Elys
# You can redistribute it and/or modify it under the terms of the GNU AGPLv3
# 🔑 https://www.gnu.org/licenses/agpl-3.0.html


import asyncio
import contextlib
import errno
import json
import logging
import os
import subprocess  # nosec B404
import sys
import time
import typing

import git
from elystl.tl.functions.messages import (
    GetDialogFiltersRequest,
    UpdateDialogFilterRequest,
)
from elystl.tl.types import (
    DialogFilter,
    InputBotInlineMessageID,
    InputBotInlineMessageID64,
    Message,
    TextWithEntities,
)

from .. import emojis, loader, update_git, utils, version
from .._internal import restart
from ..inline.types import BotInlineCall, InlineCall

logger = logging.getLogger(__name__)
NO_GIT = os.environ.get("ELYS_NO_GIT") == "1"

os.environ["GIT_TERMINAL_PROMPT"] = "0"
os.environ["GIT_ASKPASS"] = "echo"


@loader.tds
class UpdaterMod(loader.Module):
    """Updates itself, tracks latest Gabriel releases, and notifies you, if update is required"""

    strings = {  # noqa: RUF012
        "name": "Updater",
        "premium_logo": "{e:gabriel_logo} Gabriel",
    }
    _EMFILE_FETCH_BACKOFF = 900

    def __init__(self):
        self._install_lock = asyncio.Lock()
        self._notified = None
        self._last_emfile_warning = 0.0
        self._last_git_fetch = 0.0
        self._git_fetch_backoff_until = 0.0
        self.config = loader.ModuleConfig(
            loader.ConfigValue(
                "disable_notifications",
                doc=lambda: self.strings["_cfg_doc_disable_notifications"],
                validator=loader.validators.Boolean(),
            ),
            loader.ConfigValue(
                "autoupdate",
                False,
                doc=lambda: self.strings["_cfg_doc_autoupdate"],
                validator=loader.validators.Boolean(),
            ),
            loader.ConfigValue(
                "check_interval",
                1800,
                doc=lambda: self.strings["_cfg_doc_check_interval"],
                validator=loader.validators.Integer(minimum=60),
            ),
        )

    async def _set_autoupdate_state(self, call: BotInlineCall, state: bool):
        self.set("autoupdate_answered", True)
        self.config["autoupdate"] = state

        text = (
            self.strings["autoupdate_on"]
            if state
            else self.strings["autoupdate_off"].format(prefix=self.get_prefix())
        )

        await call.answer(utils.remove_html(text), show_alert=True)
        await call.delete()

    @staticmethod
    def _is_emfile_error(error: BaseException) -> bool:
        current: BaseException | None = error
        while current is not None:
            if isinstance(current, OSError) and current.errno in (
                errno.EMFILE,
                errno.EAGAIN,
            ):
                return True

            current = current.__cause__ or current.__context__

        return False

    def _log_git_poll_error(self, error: Exception):
        if self._is_emfile_error(error):
            now = time.monotonic()
            self._git_fetch_backoff_until = max(
                self._git_fetch_backoff_until,
                now + self._EMFILE_FETCH_BACKOFF,
            )
            if now - self._last_emfile_warning >= 300:
                logger.warning(
                    "Failed to build changelog: too many open files; "
                    "pausing remote fetch attempts"
                )
                self._last_emfile_warning = now
        else:
            logger.exception("Failed to build changelog")

    def _icon(self, name):
        return emojis.get_emoji(
            f"gabriel_{name}", use_custom=self._client.elys_me.premium
        )

    def _button(self, label, icon, **kwargs):
        emoji_id, fallback = emojis.EMOJI_REGISTRY[f"gabriel_{icon}"]
        if self._client.elys_me.premium:
            return {"text": label, "emoji_id": emoji_id, **kwargs}
        return {"text": f"{fallback} {label}", **kwargs}

    def _changes(self, state):
        lines = [
            "• " + utils.escape_html(title[:140])
            for title in state.titles
        ]
        if state.count > len(lines):
            lines.append(f"… ещё {state.count - len(lines)}")
        return "\n".join(lines)

    def _preview(self):
        return update_git.preview(self._repo_root())

    @staticmethod
    def _repo_root():
        return os.path.dirname(utils.get_base_dir())

    def get_changelog(self):
        if NO_GIT:
            return False
        try:
            return self._changes(self._preview()) or False
        except Exception as exc:
            self._log_git_poll_error(exc)
            return False

    def get_latest(self):
        if NO_GIT:
            return ""
        try:
            with git.Repo(self._repo_root()) as repo:
                return repo.commit(f"origin/{version.branch}").hexsha
        except Exception:
            return ""

    async def check_for_updates(self) -> bool:
        if NO_GIT:
            return False
        try:
            if time.monotonic() - self._last_git_fetch >= self.config["check_interval"]:
                state = await asyncio.to_thread(self._preview)
                return bool(state.count)
            latest = self.get_latest()
            return bool(latest and latest != utils.get_git_hash())
        except Exception:
            return False

    @loader.loop(interval=60, autostart=True)
    async def poller(self):
        now = time.monotonic()
        if NO_GIT or now < self._git_fetch_backoff_until:
            return
        if now - self._last_git_fetch < max(60, self.config["check_interval"]):
            return
        self._last_git_fetch = now
        try:
            state = await asyncio.to_thread(self._preview)
        except Exception as exc:
            self._log_git_poll_error(exc)
            return
        if not state.count or state.target in (
            self.get("ignore_permanent", False), self._notified
        ):
            return

        if self.config["autoupdate"] and state.small and not state.dirty:
            # Automatic installation is an explicit setting, never a form fallback.
            msg = await self._client.send_message(
                self.inline.bot_username,
                self._menu_text(state) + "\n\n<b>Автоматическое обновление</b>",
                link_preview=False,
            )
            await self._install(msg, state.branch, state.current, state.target)
            self._notified = state.target
            return

        if self.config["disable_notifications"] and not self.config["autoupdate"]:
            return
        notification = await self.inline.bot.send_message(
            self.tg_id,
            self._menu_text(state),
            disable_web_page_preview=True,
            reply_markup=self.inline.generate_markup([[
                self._button("Открыть меню", "download", data="gabriel/update"),
                self._button("Пропустить", "error", data=f"gabriel/skip/{state.target}"),
            ]]),
        )
        self._notified = state.target
        await self._delete_all_upd_messages()
        self.set("upd_msg", notification.message_id)

    async def _delete_all_upd_messages(self):
        if previous := self.get("upd_msg"):
            with contextlib.suppress(Exception):
                await self.inline.bot.delete_message(self.tg_id, previous)

    @loader.callback_handler()
    async def update_call(self, call: InlineCall):
        """Open the confirmation menu, including for previously sent notifications."""
        if call.sender_id != self.tg_id:
            return
        data = call.data or ""
        if data in {"elys/update", "gabriel/update"}:
            await call.answer("Открываю меню в Избранном")
            await self.invoke("update", peer="me")
        elif data == "elys/ignore_upd" or data.startswith("gabriel/skip/"):
            target = self.get_latest() if data == "elys/ignore_upd" else data.split("/")[-1]
            if target:
                self.set("ignore_permanent", target)
                await call.answer(self.strings["latest_disabled"], show_alert=True)
                await call.delete()

    @loader.command()
    async def changelog(self, message: Message):
        """Shows the changelog of the last major update"""
        path = os.path.join(os.path.dirname(utils.get_base_dir()), "CHANGELOG.md")
        with open(path, encoding="utf-8") as f:  # noqa: ASYNC230
            changelog = f.read().split("##")[1].strip()
        changelog = changelog.split("\n# ", 1)[0].strip()
        logo = emojis.get_emoji("gabriel_logo", use_custom=self._client.elys_me.premium)
        changelog = changelog.replace("🪽", logo, 1)

        await utils.answer(message, self.strings["changelog"].format(changelog))

    @loader.command()
    async def restart(self, message: Message):
        args = utils.get_args_raw(message)
        secure_boot = any(trigger in args for trigger in ("--secure-boot", "-sb"))
        try:
            if (
                "-f" in args
                or not self.inline.init_complete
                or not await self.inline.form(
                    message=message,
                    text=self.strings[
                        "secure_boot_confirm" if secure_boot else "restart_confirm"
                    ],
                    reply_markup=[
                        {
                            "text": self.strings["btn_restart"],
                            "callback": self.inline_restart,
                            "args": (secure_boot,),
                            "style": "primary",
                        },
                        {
                            "text": self.strings["cancel"],
                            "action": "close",
                            "style": "danger",
                        },
                    ],
                )
            ):
                raise RuntimeError("Form display failed")
        except Exception:  # noqa: BLE001
            await self.restart_common(message, secure_boot)

    async def inline_restart(self, call: InlineCall, secure_boot: bool = False):
        await self.restart_common(call, secure_boot=secure_boot)

    @staticmethod
    def _serialize_inline_message_id(
        inline_message_id: str | InputBotInlineMessageID | InputBotInlineMessageID64,
    ) -> str:
        if isinstance(
            inline_message_id,
            (InputBotInlineMessageID, InputBotInlineMessageID64),
        ):
            return typing.cast(str, inline_message_id.to_json())

        return inline_message_id

    @staticmethod
    def _deserialize_inline_message_id(
        inline_message_id: str,
    ) -> str | InputBotInlineMessageID | InputBotInlineMessageID64:
        try:
            data = json.loads(inline_message_id)
        except (TypeError, ValueError):
            return inline_message_id

        if not isinstance(data, dict):
            return inline_message_id

        if data.get("_") == "InputBotInlineMessageID":
            return InputBotInlineMessageID(
                dc_id=data["dc_id"],
                id=data["id"],
                access_hash=data["access_hash"],
            )

        if data.get("_") == "InputBotInlineMessageID64":
            return InputBotInlineMessageID64(
                dc_id=data["dc_id"],
                owner_id=data["owner_id"],
                id=data["id"],
                access_hash=data["access_hash"],
            )

        return inline_message_id

    @staticmethod
    def _parse_legacy_update_message_ref(
        message_ref: typing.Any,
    ) -> tuple[int, int] | None:
        if not isinstance(message_ref, str):
            return None

        parts = message_ref.split(":")
        if len(parts) != 2:
            return None

        try:
            return int(parts[0]), int(parts[1])
        except ValueError:
            return None

    async def process_restart_message(self, msg_obj: InlineCall | Message):
        inline_message_id = getattr(msg_obj, "inline_message_id", None)
        self.set(
            "selfupdatemsg",
            (
                self._serialize_inline_message_id(inline_message_id)
                if inline_message_id is not None
                else f"{utils.get_chat_id(msg_obj)}:{msg_obj.id}"
            ),
        )

    async def restart_common(
        self,
        msg_obj: InlineCall | Message,
        secure_boot: bool = False,
    ):
        if (
            hasattr(msg_obj, "form")
            and isinstance(msg_obj.form, dict)
            and "uid" in msg_obj.form
            and msg_obj.form["uid"] in self.inline._units
            and "message" in self.inline._units[msg_obj.form["uid"]]
        ):
            message = self.inline._units[msg_obj.form["uid"]]["message"]
        else:
            message = msg_obj

        if secure_boot:
            self._db.set(loader.__name__, "secure_boot", True)

        msg_obj = await utils.answer(
            msg_obj,
            self.strings["restarting_caption"].format("Gabriel"),
        )

        await self.process_restart_message(msg_obj)

        self.db.set("Updater", "modules_count", len(self.allmodules.modules))

        self.set("restart_ts", time.time())

        handler = logging.getLogger().handlers[0]
        handler.setLevel(logging.CRITICAL)

        for client in self.allclients:
            # Terminate main loop of all running clients
            # Won't work if not all clients are ready
            if client is not message.client:
                await client.disconnect()

        await message.client.disconnect()
        restart()

    @staticmethod
    def req_common():
        # Now we have downloaded new code, install requirements
        logger.debug("Installing new requirements...")
        cmd = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "-r",
            os.path.join(
                os.path.dirname(utils.get_base_dir()),
                "requirements.txt",
            ),
        ]
        if sys.prefix == sys.base_prefix:
            cmd.append("--user")

        try:
            subprocess.run(  # nosec B603
                cmd,
                check=True,
                timeout=600,
                capture_output=True,
            )
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            logger.exception("Req install failed")
            return False
        return True

    def _menu_text(self, state):
        branch = utils.escape_html(state.branch)
        lines = [
            f"{self._icon('logo')} <b>Gabriel · Обновления</b>",
            "",
            f'<a href="https://github.com/Mirezon/Gabriel">Mirezon/Gabriel</a> · <code>{branch}</code>',
            f"Установлено  <code>{state.current[:8]}</code>",
        ]
        if state.count:
            lines += [
                f"Доступно  <code>{state.target[:8]}</code>",
                "",
                f"{self._icon('star')} <b>Что изменилось</b> · {state.count}",
                self._changes(state),
            ]
            if not state.dirty:
                lines += ["", "После установки Gabriel перезапустится."]
        else:
            lines += ["", f"{self._icon('success')} Установлена последняя версия."]
        if state.dirty:
            lines += [
                "",
                f"{self._icon('warning')} Есть локальные изменения. "
                "Сохрани их в Git и проверь обновления ещё раз.",
            ]
        return "\n".join(lines)

    def _menu_buttons(self, state):
        rows = []
        if state.count and not state.dirty:
            rows.append([self._button(
                "Установить и перезапустить", "download",
                callback=self.inline_update,
                args=(state.branch, state.current, state.target),
                style="success", force_me=True,
            )])
        base = "https://github.com/Mirezon/Gabriel"
        url = (
            f"{base}/compare/{state.current}...{state.target}"
            if state.count else f"{base}/commit/{state.current}"
        )
        rows.append([self._button("Изменения на GitHub", "module", url=url)])
        rows.append([
            self._button("Проверить ещё раз", "search", callback=self._refresh, force_me=True),
            self._button("Отмена" if state.count else "Закрыть", "error", action="close"),
        ])
        return rows

    async def _show_updates(self, message, *, refresh=False):
        if NO_GIT:
            await utils.answer(message, "Запусти Gabriel без --no-git для проверки обновлений.")
            return
        try:
            state = await asyncio.to_thread(self._preview)
            text = self._menu_text(state)
            buttons = self._menu_buttons(state)
            if refresh:
                await message.edit(text, reply_markup=buttons)
                return
            if self.inline.init_complete and await self.inline.form(
                message=message, text=text, reply_markup=buttons, force_me=True,
            ):
                return
            error = "Не удалось показать кнопки."
        except update_git.UpdateError as exc:
            error = utils.escape_html(str(exc))
        except Exception:
            logger.exception("Could not display Gabriel update menu")
            error = "Не удалось открыть меню обновлений."
        await utils.answer(
            message,
            f"{self._icon('warning')} {error}\nОбновление не запущено.",
        )

    @loader.command()
    async def update(self, message: Message):
        """Проверить изменения Gabriel и подтвердить установку."""
        await self._show_updates(message)

    async def _refresh(self, call: InlineCall):
        if call.sender_id != self.tg_id:
            return
        await call.answer("Проверяю GitHub…")
        await self._show_updates(call, refresh=True)

    async def inline_update(self, call: InlineCall, branch: str, current: str, target: str):
        if call.sender_id != self.tg_id or NO_GIT or current == target:
            return
        await self._install(call, branch, current, target)

    async def _install(self, message, branch, current, target):
        if self._install_lock.locked():
            await utils.answer(message, "Gabriel уже устанавливает обновление.")
            return
        async with self._install_lock:
            try:
                await utils.answer(message, self.strings["downloading"], reply_markup=[])
                requirements = await asyncio.to_thread(
                    update_git.apply, self._repo_root(), branch, current, target
                )
            except update_git.UpdateError as exc:
                await utils.answer(
                    message,
                    f"{self._icon('warning')} {utils.escape_html(str(exc))}\n"
                    f"Повтори <code>{self.get_prefix()}update</code>.",
                )
                return
            except Exception:
                logger.exception("Could not install Gabriel update")
                await utils.answer(message, "Ошибка при обновлении. Перезапуск отменён.")
                return

            if requirements:
                await utils.answer(message, self.strings["installing"])
                if not await asyncio.to_thread(self.req_common):
                    await utils.answer(
                        message,
                        "Код обновлён, но зависимости не установлены. "
                        "Проверь requirements.txt перед перезапуском.",
                    )
                    return
            await self.restart_common(message)

    async def _git_switch_branch(self, target_branch: str) -> bool:
        return await asyncio.to_thread(
            update_git.switch_branch, self._repo_root(), target_branch
        )

    async def _branch_same(self, call: InlineCall, b: str):
        await call.answer(
            self.strings["branch_already_on"].format(branch=b), show_alert=True
        )

    async def _branch_restart(self, call: InlineCall):
        await self.restart_common(call)

    async def _switch_branch_cb(self, call: InlineCall, target_branch: str):
        await call.edit(
            self.strings["branch_switching"].format(branch=target_branch),
            reply_markup=[],
        )
        try:
            req_update = await self._git_switch_branch(target_branch)
            if req_update and not await asyncio.to_thread(self.req_common):
                raise update_git.UpdateError("Не удалось установить зависимости.")
        except Exception as e:
            logger.exception("Failed to switch branch to %s", target_branch)
            await call.edit(
                self.strings["branch_switch_fail"].format(
                    branch=target_branch,
                    error=utils.escape_html(str(e)),
                ),
                reply_markup=[
                    [
                        {
                            "text": self.strings["cancel"],
                            "action": "close",
                            "style": "danger",
                        }
                    ]
                ],
            )
            return

        await call.edit(
            self.strings["branch_switched"].format(branch=target_branch),
            reply_markup=[
                [
                    {
                        "text": self.strings["branch_btn_restart"],
                        "callback": self._branch_restart,
                        "style": "success",
                    },
                    {
                        "text": self.strings["branch_btn_later"],
                        "action": "close",
                        "style": "danger",
                    },
                ]
            ],
        )

    @loader.command(
        ru_doc="[ветка] - Выбрать или сменить ветку обновлений юзербота (master, beta, dev)",
        ua_doc="[гілка] - Обрати або змінити гілку оновлень юзербота (master, beta, dev)",
        en_doc="[branch] - Choose or switch userbot update branch (master, beta, dev)",
    )
    async def branch(self, message: Message):
        """[branch] - Choose or switch userbot update branch (master, beta, dev)"""
        if NO_GIT:
            await utils.answer(
                message,
                "<b>Git is disabled. Start Gabriel without the --no-git option to enable updates.</b>",
            )
            return

        target = utils.get_args_raw(message).strip().lower()
        branches = ["master", "beta", "dev"]
        current = str(version.branch).strip()

        if target:
            if target not in branches:
                await utils.answer(
                    message,
                    self.strings["branch_invalid"].format(
                        target=utils.escape_html(target),
                        available=", ".join(branches),
                    ),
                )
                return

            if target == current:
                await utils.answer(
                    message,
                    self.strings["branch_already_on"].format(branch=target),
                )
                return

            msg_obj = await utils.answer(
                message,
                self.strings["branch_switching"].format(branch=target),
            )
            try:
                req_update = await self._git_switch_branch(target)
                if req_update and not await asyncio.to_thread(self.req_common):
                    raise update_git.UpdateError("Не удалось установить зависимости.")
            except Exception as e:
                logger.exception("Failed to switch branch to %s", target)
                await utils.answer(
                    msg_obj,
                    self.strings["branch_switch_fail"].format(
                        branch=target,
                        error=utils.escape_html(str(e)),
                    ),
                )
                return

            if self.inline.init_complete:
                await self.inline.form(
                    message=msg_obj,
                    text=self.strings["branch_switched"].format(branch=target),
                    reply_markup=[
                        [
                            {
                                "text": self.strings["branch_btn_restart"],
                                "callback": self._branch_restart,
                                "style": "success",
                            },
                            {
                                "text": self.strings["branch_btn_later"],
                                "action": "close",
                                "style": "danger",
                            },
                        ]
                    ],
                )
            else:
                await utils.answer(
                    msg_obj,
                    self.strings["branch_switched"].format(branch=target),
                )
            return

        # Инлайн меню
        buttons = []
        for b in branches:
            if b == current:
                buttons.append(
                    {
                        "text": b,
                        "callback": self._branch_same,
                        "args": (b,),
                        "style": "success",
                    }
                )
            else:
                buttons.append(
                    {
                        "text": b,
                        "callback": self._switch_branch_cb,
                        "args": (b,),
                        "style": "secondary",
                    }
                )

        markup = [
            buttons,
            [
                {
                    "text": self.strings["branch_btn_close"],
                    "action": "close",
                    "style": "danger",
                }
            ],
        ]

        text = self.strings["branch_menu"].format(current=current)

        if not self.inline.init_complete or not await self.inline.form(
            message=message,
            text=text,
            reply_markup=markup,
        ):
            await utils.answer(
                message,
                text
                + f"\n\n<i>Для смены ветки укажи её имя, например: <code>{self.get_prefix()}branch beta</code></i>",
            )

    @loader.command()
    async def autoupdate(self, message: Message):
        """| switch autoupdate state"""
        self.config["autoupdate"] = not self.config["autoupdate"]
        if self.config["autoupdate"]:
            await utils.answer(message, self.strings["autoupdate_on"])
        else:
            await utils.answer(
                message, self.strings["autoupdate_off"].format(prefix=self.get_prefix())
            )

    @loader.command()
    async def source(self, message: Message):
        await utils.answer(
            message,
            self.strings["source"].format("https://github.com/Mirezon/Gabriel"),
        )

    async def client_ready(self):
        with contextlib.suppress(Exception):
            await self.update_complete()

        try:
            with git.Repo():
                pass
        except Exception as e:
            raise loader.LoadError("Can't load due to repo init error") from e

        if not self.get("autoupdate_answered"):
            self.set("autoupdate_answered", self.get("autoupdate", False))

        if not self.get("do_not_create", False):
            try:
                await self._add_folder()
            except Exception:
                logger.exception("Failed to add folder!")
            else:
                self.set("do_not_create", True)

        if not self.config["autoupdate"] and not self.get("autoupdate_answered", False):
            await self.inline.bot.send_photo(
                self.tg_id,
                photo="https://raw.githubusercontent.com/Mirezon/Gabriel/master/assets/gabriel-banner.png",
                caption=self.strings["autoupdate"],
                reply_markup=self.inline.generate_markup(
                    [
                        [
                            {
                                "text": "✅ Turn on",
                                "callback": self._set_autoupdate_state,
                                "args": (True,),
                                "style": "success",
                            }
                        ],
                        [
                            {
                                "text": "🚫 Turn off",
                                "callback": self._set_autoupdate_state,
                                "args": (False,),
                                "style": "danger",
                            }
                        ],
                    ]
                ),
            )

    async def _add_folder(self):
        filters = (await self._client(GetDialogFiltersRequest())).filters
        for folder in filters:
            title = getattr(folder, "title", None)
            if getattr(title, "text", title) == "Gabriel":
                return

        next_id = max([1, *(getattr(f, "id", 0) for f in filters)]) + 1
        pinned = []
        if self.inline.init_complete:
            pinned.append(await self._client.get_input_entity(self.inline.bot_id))
        channel = await self._db.ensure_content_channel()
        service = await self._client.get_input_entity(channel)
        await self._client(UpdateDialogFilterRequest(
            next_id,
            DialogFilter(
                next_id,
                title=TextWithEntities(text="Gabriel", entities=[]),
                pinned_peers=pinned,
                include_peers=[service],
                exclude_peers=[],
            ),
        ))

    async def update_complete(self):
        ms = self.get("selfupdatemsg")
        if ms is None:
            return

        logger.debug("Self update successful! Edit message")
        start = self.get("restart_ts")
        try:
            took = round(time.time() - start)
        except Exception:  # noqa: BLE001
            took = "n/a"

        msg = self.strings["success"].format(utils.ascii_face(), took)

        try:
            if legacy_message_ref := self._parse_legacy_update_message_ref(ms):
                chat_id, message_id = legacy_message_ref
                await self._client.edit_message(chat_id, message_id, msg)
                return

            await self.inline.bot.edit_message_text(
                inline_message_id=self._deserialize_inline_message_id(str(ms)),
                text=self.inline.sanitise_text(msg),
            )
        except Exception:
            logger.debug("Failed to edit update_complete message", exc_info=True)

    async def full_restart_complete(self, secure_boot: bool = False):
        start = self.get("restart_ts")

        try:
            took = round(time.time() - start)
        except Exception:  # noqa: BLE001
            took = "n/a"

        self.set("restart_ts", None)
        ms = self.get("selfupdatemsg")

        failed_modules = getattr(self.allmodules, "failed_modules", None)
        if failed_modules is not None:
            fails = len(failed_modules)
        else:
            modules_count = self.db.get("Updater", "modules_count")
            try:
                modules_count = int(modules_count)
            except Exception:  # noqa: BLE001
                modules_count = len(self.allmodules.modules)
            fails = max(0, modules_count - len(self.allmodules.modules))

        self.db.set("Updater", "modules_count", len(self.allmodules.modules))

        if fails == 0:
            msg = self.strings[
                "secure_boot_complete" if secure_boot else "full_success"
            ].format(utils.ascii_face(), took)
        else:
            msg = self.strings[
                "secure_boot_fail" if secure_boot else "full_fail"
            ].format(utils.ascii_face(), took, fails)

        if ms is None:
            return

        self.set("selfupdatemsg", None)

        try:
            logger.debug("Editing restart complete message: %s", msg)
            if legacy_message_ref := self._parse_legacy_update_message_ref(ms):
                chat_id, message_id = legacy_message_ref
                await self._client.edit_message(chat_id, message_id, msg)

                async def _delete_legacy():
                    await asyncio.sleep(60)
                    with contextlib.suppress(Exception):
                        await self._client.delete_messages(chat_id, message_id)

                asyncio.ensure_future(_delete_legacy())
                return

            await self.inline.bot.edit_message_text(
                inline_message_id=self._deserialize_inline_message_id(str(ms)),
                text=self.inline.sanitise_text(msg),
            )
        except Exception:
            logger.exception("Failed to edit restart complete message")

    @loader.command()
    async def rollback(self, message: Message):
        if not (args := utils.get_args_raw(message)).isdigit():
            await utils.answer(message, self.strings["invalid_args"])
            return
        if int(args) > 10:
            await utils.answer(message, self.strings["rollback_too_far"])
            return
        await self.inline.form(
            message=message,
            text=self.strings["rollback_confirm"].format(num=args),
            reply_markup=[
                [
                    {
                        "text": "✅",
                        "callback": self.rollback_confirm,
                        "args": [args],
                        "style": "success",
                    }
                ],
                [
                    {
                        "text": "❌",
                        "action": "close",
                        "style": "danger",
                    }
                ],
            ],
        )

    async def rollback_confirm(self, call: InlineCall, number: int):
        await utils.answer(call, self.strings["rollback_process"].format(num=number))
        try:
            await asyncio.to_thread(update_git.rollback, self._repo_root(), int(number))
        except update_git.UpdateError as exc:
            await utils.answer(call, utils.escape_html(str(exc)))
            return
        await self.restart_common(call)

    def _gabriel_logo(self):
        logo = emojis.get_emoji("gabriel_logo", use_custom=self._client.elys_me.premium)
        return f"{logo} Gabriel"

    async def ubstop_func(self, call: Message | InlineCall):
        await utils.answer(
            call,
            self.strings["ub_stop"].format(emoji=self._gabriel_logo()),
        )

        sys.exit()

    @loader.command()
    async def ubstop(self, message: Message):
        """| stops your userbot"""

        args = utils.get_args(message)
        if "-f" in args or "--force" in args:
            await self.ubstop_func(message)
            return

        await self.inline.form(
            message=message,
            text=self.strings["stop_ub_confirm"].format(
                self._gabriel_logo()
            ),
            reply_markup=[
                [
                    {
                        "text": "✅",
                        "callback": self.ubstop_func,
                        "style": "primary",
                    },
                ],
                [{"text": "❌", "action": "close", "style": "primary"}],
            ],
            silent=True,
        )
