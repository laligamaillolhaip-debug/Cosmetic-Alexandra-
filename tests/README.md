# Запуск тестов «Ядра»

Команды для Windows выполняются из корня проекта в PowerShell. Нужны Python 3.12 и Node.js с npm.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
npm ci
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest -q
```

Отдельные проверки:

```powershell
npm run test:frontend
.\.venv\Scripts\python.exe -m pytest -q tests/backend --cov=app --cov-report=term-missing
.\.venv\Scripts\python.exe -m pytest -q tests/frontend/e2e -m e2e
```

Pytest создаёт временные базы SQLite. Playwright запускает FastAPI на порту 8011, открывает отдельный контекст Chromium для каждого теста и подменяет ответы модели. При падении сценария сохраняется трасса в `playwright-artifacts/`. Её можно открыть командой `python -m playwright show-trace путь_к_архиву.zip`.

## Коллекция API

В первом терминале запусти тестовый сервер с отдельной базой. Порт 8011 должен быть свободен.

```powershell
$env:E2E_DB_PATH = Join-Path ([IO.Path]::GetTempPath()) ("yadro-" + [guid]::NewGuid().ToString("N") + ".sqlite")
.\.venv\Scripts\python.exe tests/frontend/e2e/server.py
```

Импортируй `tests/api/yadro_api_smoke.postman_collection.json` и `tests/api/yadro_local.postman_environment.json` в Postman, выбери импортированную среду и запусти коллекцию целиком. Вариант запуска через командную строку:

```powershell
npx --yes newman@6.2.1 run tests/api/yadro_api_smoke.postman_collection.json -e tests/api/yadro_local.postman_environment.json
```

Первый запрос создаёт отдельный аккаунт. Последний запрос проверяет, что после выхода сессия закрыта. Сервер возвращает стабильные ответы модели для проверки чата и полного цикла предложения ухода.

## Мутационное тестирование

В Ubuntu под WSL или в Linux подготовь виртуальное окружение и выполни команды из корня проекта.

```bash
python3 -m pip install -r backend/requirements-dev.txt
python3 tests/run_mutation.py --out /tmp/yadro-mutation-report --workers 6
```

Сценарий копирует сервер, интерфейс и проверки во временную папку. Так mutmut видит модули под теми же именами `app.services.*`, что и FastAPI. Конфигурация в `backend/pyproject.toml` задаёт область мутаций и выбранные проверки. Результат включает журнал запуска, список мутантов по статусам и JSON со сводными числами.
