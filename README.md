# T.Anime

Десктопный сайт-каталог с просмотром аниме, пользовательскими списками, отзывами, мини-игрой и подпиской T+. Интерфейс использует Django Templates, HTML, CSS и JavaScript. Каталог и данные пользователей хранятся в PostgreSQL.

Источник дизайна — [макет Umzik в Figma](https://www.figma.com/design/gHyqUhoYYDWc5CdiZNOmPk/Umzik?node-id=0-1).

## Запуск в Windows PowerShell

Выполняйте команды из корня проекта. Ниже показан запуск с Python 3.11 и локальным PostgreSQL 18 с ICU для регистронезависимого поиска по кириллице.

```powershell
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    py -3.11 -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
    $secret = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"
    (Get-Content -LiteralPath '.env') -replace '^DJANGO_SECRET_KEY=$', "DJANGO_SECRET_KEY=$secret" |
        Set-Content -LiteralPath '.env' -Encoding ASCII
}
```

### Подключение к обычному PostgreSQL

Если локальный сервер работает на порту `5432`, откройте `psql.exe` от имени администратора базы. Укажите установленную версию PostgreSQL в пути при необходимости.

```powershell
$pgBin = Join-Path $env:ProgramFiles 'PostgreSQL\18\bin'
& (Join-Path $pgBin 'psql.exe') -h 127.0.0.1 -p 5432 -U postgres -d postgres
```

Выполните команды в `psql`, если у проекта ещё нет отдельной роли и базы. Команда `\password` предложит ввести пароль интерактивно. Право `CREATEDB` нужно Django для создания отдельной тестовой базы.

```sql
CREATE ROLE t_anime LOGIN CREATEDB;
\password t_anime
CREATE DATABASE t_anime OWNER t_anime;
\q
```

В `.env` укажите `DB_HOST=127.0.0.1`, `DB_PORT=5432`, `DB_NAME=t_anime`, `DB_USER=t_anime` и заданный вами `DB_PASSWORD`. Для уже существующей проектной базы используйте её параметры. Файл `.env` хранится локально.

### Изолированный PostgreSQL на этой рабочей станции

Для проекта уже настроен отдельный экземпляр PostgreSQL, доступный через `127.0.0.1:55432`. Проектный `.env` содержит параметры этого экземпляра. После перезагрузки проверьте его состояние и запустите при необходимости.

```powershell
$pgCtl = Join-Path $env:ProgramFiles 'PostgreSQL\18\bin\pg_ctl.exe'
$pgRoot = Join-Path $env:USERPROFILE '.codex\local-data\t-anime-postgresql'
$pgData = Join-Path $pgRoot 'data'
& $pgCtl status -D $pgData
if ($LASTEXITCODE -ne 0) {
    & $pgCtl start -D $pgData -l (Join-Path $pgRoot 'server.log') -w
}
```

### Миграции, демонстрационные данные и запуск

```powershell
& .\.venv\Scripts\python.exe manage.py migrate
& .\.venv\Scripts\python.exe manage.py seed_demo
& .\.venv\Scripts\python.exe manage.py createsuperuser
& .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Откройте [T.Anime](http://127.0.0.1:8000/) или [Django Admin](http://127.0.0.1:8000/admin/). Для проверки обычного личного кабинета зарегистрируйте отдельный аккаунт через сайт.

Чтобы показать заполненные разделы личного кабинета, после подтверждения почты добавьте данные для своего имени пользователя.

```powershell
& .\.venv\Scripts\python.exe manage.py seed_demo --profile YourUsername
```

### Проверки

```powershell
& .\.venv\Scripts\python.exe manage.py check
& .\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
& .\.venv\Scripts\python.exe manage.py test
```

## Локальные интеграции

- **Почта.** При настройках из `.env.example` письма с кодами подтверждения и восстановления появляются в `var/mail/`. Для доставки через SMTP укажите `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` и параметры своего SMTP-сервера в `.env`.
- **Google OAuth.** Для входа через Google добавьте `GOOGLE_CLIENT_ID` и `GOOGLE_CLIENT_SECRET` в `.env`. Зарегистрируйте URI перенаправления `http://127.0.0.1:8000/account/google/callback/` для локального адреса, указанного выше. Для другого хоста укажите соответствующий URI. Вход по паролю доступен и без этих параметров.
- **T+.** Подписка и платежи работают в демонстрационном режиме. Для проверки платёжного сценария используйте предусмотренный интерфейсом тестовый способ оплаты. Реальных списаний нет.
- **Воспроизведение.** В демонстрационных сериях используется локальный 24-секундный ролик `static/media/demo.mp4`, созданный для проекта из синтетической анимации и звука. Альтернативные дорожки и разрешения задаются на странице серии в Django Admin. Плеер выбирает доступный источник с учётом настроек зрителя.
- **Мини-игра.** Начните одиночную игру или нажмите «Найти соперника» в двух независимых сессиях. В демонстрационной базе находят тайтлы по описанию и вводят название вручную. Проверка принимает любой регистр букв и лишние пробелы. Вопрос с правильным названием и разрешённым фрагментом опенинга можно добавить в Django Admin.

## Материалы

- Иллюстрации, постеры и авторские элементы из макета сохранены в `static/figma/` и `static/images/`. Фирменные SVG из Frame 5 находятся в `static/icons/`.
- Geologica, Google Sans Flex и Comic Relief размещены локально в `static/fonts/` вместе с лицензиями SIL Open Font License. [Geologica](https://github.com/google/fonts/tree/main/ofl/geologica), [Google Sans Flex](https://github.com/google/fonts/tree/main/ofl/googlesansflex), [Comic Relief](https://github.com/google/fonts/tree/main/ofl/comicrelief).
- Текущее состояние реализации и результаты проверок зафиксированы в [PROGRESS.md](PROGRESS.md).
