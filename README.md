![Gabriel](assets/gabriel-banner.png)

# Gabriel

A modular Telegram userbot based on [Elys](https://github.com/ZavozDevs/Elys) by ZavozDevs. [Русский](README_RU.md)

## Module manager

Send `.gmods` in Saved Messages, or search by name or command with `.gmods info`. Open a module to configure it, hide it from help without disabling it, or confirm removal of an external module. The catalog lists modules from the loader’s HTTPS repositories using their `full.txt` indexes. Search by filename, review the description, commands and source code, then confirm installation. Modules have access to your account. Refresh manually or wait for the five-minute cache to expire. A check mark identifies modules loaded from the same URL. Requires a configured inline bot.

## Debian / Ubuntu · Python 3.10+

```bash
sudo apt update && sudo apt install -y git python3 python3-venv
git clone https://github.com/Mirezon/Gabriel.git
cd Gabriel
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m elys
```

Run as a regular user. Keep Telegram sessions and login codes private. Only install modules you trust. Use `.gabriel` for the version and source links. The Python package keeps its original name for compatibility.

[AGPL-3.0](LICENSE) · [Elys documentation](https://github.com/ZavozDevs/Elys/blob/master/README.md)
