![Gabriel](assets/gabriel-banner.png)

# Gabriel

Модульный юзербот Telegram на основе [Elys](https://github.com/ZavozDevs/Elys) от ZavozDevs. [English](README.md)

## Менеджер модулей

Откройте «Избранное» и отправьте `.gmods` или `.gmods info` для поиска по команде или имени. В карточке можно открыть настройки, скрыть модуль из справки или удалить внешний модуль с подтверждением. Скрытие не отключает модуль. В разделе «Каталог» нажмите «Поиск» и введите часть названия файла. Откройте карточку, проверьте описание, команды и исходный код, затем нажмите «Подтвердить установку». Модули получают доступ к аккаунту. Каталог использует HTTPS-репозитории загрузчика с индексом `full.txt`. Список обновляется через пять минут или кнопкой «Обновить». Галочка отмечает модули, загруженные по тому же URL. Для кнопок нужен настроенный инлайн-бот.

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

Запускайте от обычного пользователя. Храните файлы сессий и коды входа в секрете. Устанавливайте только проверенные модули. Команда `.gabriel` показывает версию и ссылки на исходники. Имя пакета `elys` сохранено для совместимости.

[AGPL-3.0](LICENSE) · [Elys documentation](https://github.com/ZavozDevs/Elys/blob/master/README_RU.md)
