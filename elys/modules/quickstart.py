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

import logging

from .. import loader, translations, utils
from ..inline.types import BotInlineCall

logger = logging.getLogger(__name__)


@loader.tds
class Quickstart(loader.Module):
    """Notifies user about userbot installation"""

    strings = {  # noqa: RUF012
        "name": "Quickstart",
    }

    async def client_ready(self):
        self.text = lambda: self.strings["base"].format(
            utils.get_platform_emoji()
            if self.client.elys_me.premium is True
            else "Gabriel"
        )

        try:
            content_channel = await self.db.ensure_content_channel()

            if not content_channel:
                raise RuntimeError("Failed to get or create content channel!")

            forum_entity = None
            existing_forum_id = self.db.get("elys.forums", "forum_id", None)

            if existing_forum_id:
                try:
                    forum_entity = await self.client.get_entity(existing_forum_id)
                except Exception:  # noqa: BLE001
                    forum_entity = None

            if not forum_entity:
                try:
                    if not getattr(content_channel, "forum", False):
                        from elystl.tl.functions.channels import ToggleForumRequest

                        try:
                            await self.client(
                                ToggleForumRequest(
                                    channel=content_channel,
                                    enabled=True,
                                )
                            )
                            content_channel.forum = True
                        except Exception as e:  # noqa: BLE001
                            logger.debug(
                                f"Channel might already be a forum or conversion failed: {e}"
                            )

                    forum_entity = content_channel
                    self.db.set("elys.forums", "forum_id", int(content_channel.id))
                except Exception:  # noqa: BLE001
                    forum_entity = content_channel

            required_topics = [
                (
                    "Logs",
                    "📊 Inline logs and error reports will be stored here",
                    5287626244895058706,
                ),
                (
                    "Assets",
                    "🌆 Your Gabriel assets will be stored here",
                    5285400768935935275,
                ),
                (
                    "Backups",
                    "💾 Your Gabriel backups will be stored here",
                    5287548720735365173,
                ),
            ]

            for topic_title, topic_desc, emoji_id in required_topics:
                try:
                    await utils.asset_forum_topic(
                        client=self.client,
                        db=self.db,
                        peer=forum_entity.id if forum_entity else content_channel.id,
                        title=topic_title,
                        description=topic_desc,
                        icon_emoji_id=emoji_id,
                    )
                    logger.debug(f"Created or verified topic '{topic_title}'")
                except Exception:
                    logger.exception(f"Failed to create/verify topic '{topic_title}'")

            await utils.invite_inline_bot(self.client, content_channel)

        except Exception:
            logger.exception(
                "Can't find and/or create content channel\n"
                "This may cause several consequences, such as:\n"
                "- Non working inline-logs, backups, assets features\n"
                "- This error will occur every restart\n\n"
                "You can try solving this by leaving some channels/groups"
            )

        self.mark = lambda: [
            [
                {
                    "text": "Gabriel · GitHub",
                    "url": "https://github.com/Mirezon/Gabriel/issues",
                }
            ],
        ] + utils.chunks(
            [
                {
                    "text": self.strings.get("language", lang),
                    "data": f"elys/lang/{lang}",
                }
                for lang in translations.SUPPORTED_LANGUAGES
            ],
            3,
        )

        if self.get("no_msg"):
            return

        await self.inline.bot.send_message(
            self._client.tg_id,
            self.text(),
            reply_markup=self.inline.generate_markup(self.mark()),
            disable_web_page_preview=True,
        )

        self.set("no_msg", True)

    @loader.callback_handler()
    async def lang(self, call: BotInlineCall):
        if not call.data.startswith("elys/lang/"):
            return

        lang = call.data.split("/")[2]

        self._db.set(translations.__name__, "lang", lang)
        await self.allmodules.reload_translations()

        await self.inline.bot(call.answer(self.strings["language_saved"]))
        await call.edit(text=self.text(), reply_markup=self.mark())
