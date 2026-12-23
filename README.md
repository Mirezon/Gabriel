![Gabriel](assets/gabriel-banner.png)

# Gabriel

A modular Telegram userbot. [Русский](README_RU.md)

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
python -m gabriel
```

Run as a regular user. Keep Telegram sessions and login codes private. Only install modules you trust. Use `.gabriel` for the version and source links.

## Windows

```powershell
.\start-gabriel.ps1
```

Run from a Git checkout with dependencies installed. On first setup Gabriel creates an inline bot such as `@Gabriel_A7K2Q9_bot` and a private **Gabriel · Userbot** forum with Logs, Assets and Backups topics. Each bot gets a new random code. Existing bindings are preserved.

[AGPL-3.0](LICENSE) · [Credits](CREDITS.md)
