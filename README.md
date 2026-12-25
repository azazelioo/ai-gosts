<!-- Improved compatibility of back to top link: See: https://github.com/othneildrew/Best-README-Template/pull/73 -->


<a id="readme-top"></a>
<!-- PROJECT LOGO -->
<br />
<div align="center">
  <a href="https://github.com/your_username/document-formatter">
    <img src="images/logo.png" alt="Logo" width="80" height="80">
  </a>

<h3 align="center">Document Formatter on Agent System</h3>

  <p align="center">
    An intelligent document processing system that uses IndexRAG to validate and format documents based on custom instructions.
    <br />
    <a href="https://github.com/N0maD/document-formatter"><strong>Explore the docs »</strong></a>
    <br />
    <br />
    ·
    <a href="https://github.com/N0maD/document-formatter/issues">Report Bug</a>
    ·
    <a href="https://github.com/N0maD/document-formatter/issues">Request Feature</a>
  </p>
</div>

<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of Contents</summary>
  <ol>
    <li>
      <a href="#about-the-project">About The Project</a>
    </li>
    <li>
      <a href="#getting-started">Getting Started</a>
      <ul>
        <li><a href="#prerequisites">Prerequisites</a></li>
        <li><a href="#installation">Installation</a></li>
      </ul>
    </li>
    <li><a href="#usage">Usage</a></li>
    <li><a href="#roadmap">Roadmap</a></li>
    <li><a href="#contributing">Contributing</a></li>
    <li><a href="#contact">Contact</a></li>
    <li><a href="#acknowledgments">Acknowledgments</a></li>
  </ol>
</details>

<!-- ABOUT THE PROJECT -->
## About The Project

This project is an intelligent agent system designed to automate the processing and validation of formal documents. Unlike simple rule-based checkers, this system utilizes a [IndexRAG](https://arxiv.org/abs/2603.16415) architecture.

It parses instruction documents (guidelines, GOST standards, etc.), constructs a Knowledge Graph to understand relationships between sections and rules, and indexes content into a Vector Database for semantic search. Users can then query the system to check if their documents meet specific requirements.

**Key Features:**
*   **IndexRAG**: using idea from this paper[].
*   **LLM Powered**: Uses Mistral AI(or Qwen2.5 for local mode) for entity extraction, embedding generation, and answer synthesis.
*   **Format Support**: DOCX is a main format.
*   **Interactive UI**: Built-in FastAPI backend with a responsive HTML/JS frontend for real-time chat and processing.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

### Built With

This section should list any major frameworks/libraries used to bootstrap your project.

*   FastAPI
*   Mistral
*   ChromaDB
*   LlamaIndex
*   Docker

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- GETTING STARTED -->
## Getting Started

### Linux: Docker Compose

Нужны Docker Engine и Docker Compose v2.24+ (используется необязательный
`env_file`). Все команды ниже выполняются из корня репозитория.

Создайте конфигурацию, если `.env` ещё нет:

```sh
cp -n .env.example .env
```

**Вариант 1 — Mistral API:** оставьте `CHAT_MODE=api`, `EMBED_MODE=local`
и укажите `MISTRAL_API_KEY` в `.env`. Затем:

```sh
docker compose up -d --build
```

**Вариант 2 — локально, без API-ключа:** в `.env` установите:

```env
CHAT_MODE=local
EMBED_MODE=local
LOCAL_CHAT_BACKEND=ollama
LOCAL_CHAT_BASE_URL=http://ollama:11434
LOCAL_CHAT_MODEL=qwen2.5:3b
```

Поднимите Ollama, скачайте модель и запустите приложение:

```sh
docker compose --profile local-chat up -d ollama
docker compose exec ollama ollama pull qwen2.5:3b
docker compose --profile local-chat up -d --build
```

Интерфейс: **http://127.0.0.1:8000**, API: http://127.0.0.1:8000/docs.
Проверка и логи:

```sh
curl -f http://127.0.0.1:8000/health
docker compose logs -f app
```

Первый анализ скачивает embedding-модель; для первого запуска нужен интернет.
Локальный режим работает и без GPU, но скорость зависит от CPU и памяти.
Документы и индексы сохраняются в `app/storage`, модели — в Docker volumes.
Остановка без удаления данных:

```sh
docker compose --profile local-chat down
```

Если Docker сообщает `permission denied` для `/var/run/docker.sock`, используйте
`sudo docker compose ...` либо настройте доступ к Docker для своего пользователя.

### Разработка и тесты на Linux

Нужны Python 3.13 и `uv`:

```sh
uv sync --frozen
uv run --frozen ruff check .
uv run --frozen pytest
```

Запуск без Docker (переменные из `.env` загружаются явно):

```sh
uv run --frozen uvicorn app.main:app --host 127.0.0.1 --port 8000 --env-file .env
```

Для Ollama на хосте задайте `LOCAL_CHAT_BASE_URL=http://127.0.0.1:11434`.

[Как обрабатывается DOCX: проверка по стандарту, разметка и исправления](docs/document-pipeline.md)

Новый парсер находится в `app/parsing`, тесты — в корневом `tests/`.
API `extract` / `apply_edits` редактирует XML копии DOCX. Веб-пайплайн пока
использует прежние `document_parser` и `document_to_schema`: они сохранены
для совместимости, перевод веб-пайплайна на новый API не входит в это слияние.

Для тяжёлого API Docling (`parse` / `save` / `load`) используется
дополнительная группа `parser` единого проекта. В базовый Docker-образ Docling
не включён. Установка и запуск его тестов из корня:

```sh
uv sync --extra parser --frozen
uv run --extra parser --frozen python -m pytest tests/test_parser.py -k "test_case_46 or test_case_47 or test_case_48 or test_case_49 or test_case_50"
```

В базовом окружении пять тестов Docling пропускаются. DOCX проверяется в двух
режимах: обычное пересохранение и принудительная запись текста (`force=True`).
`extract` возвращает и скрытые данные: комментарии, удалённый текст правок и коды
полей. Не передавайте результат внешним сервисам как видимый текст документа.
Ограничения редактора описаны в [app/README.md](app/README.md).
Подробные отчёты сравнения доступны в `test-results/cases/`.

### Тестовые документы и Яндекс Диск

Все сценарии A–F находятся в одном файле `tests/test_parser.py`.
Документы лежат в `tests/fixtures/parsing/`, в папках по сценариям.
Вспомогательный код — в `tests/support/parser/`.
Запуск только A/C/E без визуального сравнения страниц:

```sh
uv sync --frozen
uv run --frozen pytest tests/test_parser.py -m "group_a or group_c or group_e" --no-visual -v
```

Для визуального сравнения используйте `--visual` вместо `--no-visual` и установите LibreOffice
(`soffice` в PATH). Единый HTML-отчёт: `test-results/report.html`.
Большой образец `41-base.docx` (106 МБ) находится локально, но исключён из Git
из-за ограничения GitHub. Для других машин загрузите его из облака в
`tests/fixtures/parsing/large_document/`. Необязательный пример Pages —
`tests/fixtures/parsing/document_origins/38-pages.docx`.

Чтобы скачать фикстуры с [Яндекс Диска](https://disk.360.yandex.ru/d/Vogwp3IzNqtxyA),
запустите отдельный скрипт из корня проекта. `.env` для этого не нужен:

```sh
uv run --frozen python scripts/download_yandex_disk.py
```

Скрипт копирует содержимое папки `fixtures` в `tests/fixtures/`, сохраняя
структуру подпапок и не перезаписывая существующие файлы. Новые файлы в этой
папке игнорируются Git; уже отслеживаемые фикстуры остаются в репозитории.

Для другой публичной ссылки на папку или файл задайте `YANDEX_DISK_PUBLIC_URL`,
а для другой папки назначения — `YANDEX_DISK_DEST`. Если в старом `.env`
задано `YANDEX_DISK_DEST=tests/fixtures/parsing`, удалите эту строку или замените
значение на `tests/fixtures`. Архивы не распаковываются. В `app/main.ipynb`
загрузку можно включить через `DOWNLOAD_FIXTURES = True`.

### Единый отчёт A–F

```sh
uv run --frozen --extra parser pytest tests/test_parser.py --no-visual -v
```

После прогона `test-results/report.html` содержит все запущенные группы A–F:
статусы, причины падений/пропусков, время и ссылки на подробные сравнения.
Те же результаты доступны в `test-results/results.csv` и `results.json`.
Отчёт записывается и при падениях тестов; ошибки подготовки и завершения
теста тоже учитываются. При запуске отдельных групп в отчёт попадёт только
текущий прогон (предыдущие результаты не подмешиваются).

Чтобы выбрать только B/D/F из того же файла, добавьте
`-m "group_b or group_d or group_f"`. Аналогично доступны маркеры остальных групп.

Для другого каталога добавьте `--parser-report-dir test-results/my-run`.
Подробные артефакты всех сценариев сохраняются в `cases/run-*/` внутри
каталога отчёта. Notebook создаёт отдельный каталог для каждого прогона и его
сводки. Тесты компаратора и вспомогательных инструментов
не относятся к сценариям A–F и в сводку не включаются.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- USAGE EXAMPLES -->
## Usage

The workflow consists of two main stages: **Indexing** and **Querying**.

1.  **Upload Files**:
    *   Select your **Document** (the work you want to check, e.g., a thesis draft).
    *   Select your **Instruction** (the rule set).
    *   Click **"Генерировать"** (Generate).

2.  **Chat with the System**:
    *   Once processing is complete, the report interface will appear.
    *   Check traceback with explanations.
    *   The system retrieves relevant rules from the graph and generates a precise answer.



<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- ROADMAP -->
## Roadmap

- [x] Basic RAG Pipeline with Mistral AI
- [x] Knowledge Graph Integration (NetworkX)
- [x] UI for File Upload and Chat
- [x] Add support for image-based docs
- [ ] User authentication and history saving
- [ ] Export validation report to PDF
- [x] Structure Agent
- [x] Logic Agent 
- [x] auto-apply changes

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTRIBUTING -->
## Contributing

Contributions are what make the open source community such an amazing place to learn, inspire, and create. Any contributions you make are **greatly appreciated**.

If you have a suggestion that would make this better, please fork the repo and create a pull request.

1.  Fork the Project
2.  Create your Feature Branch (`git checkout -b feature/AmazingFeature`)
3.  Commit your Changes (`git commit -m 'Add some AmazingFeature'`)
4.  Push to the Branch (`git push origin feature/AmazingFeature`)
5.  Open a Pull Request

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTACT -->
## Contact

Artemii Korsaev - [@AK_N0maD](https://t.me/AK_N0maD) - art.kors@yandex.ru

Project Link: [Document Formatter](https://github.com/art-kors/document-formatter)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- ACKNOWLEDGMENTS -->
## Acknowledgments

*   [Deep Learning School](https://dls.samcs.ru/)
*   [Artem Katsnelson](https://www.hse.ru/staff/akatsnelson/)
*   Alexander Gavrilov
*   [Zhenghua Bao](https://www.semanticscholar.org/author/Zhenghua-Bao/2405433579)
*   [Yi Shi](https://www.semanticscholar.org/author/Yidong-Shi/2204885006)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- MARKDOWN LINKS & IMAGES -->
<!-- https://www.markdownguide.org/basic-syntax/#reference-style-links -->
[product-screenshot]: images/screenshot.png
[FastAPI]: https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white
[FastAPI-url]: https://fastapi.tiangolo.com/
[Python]: https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white
[Python-url]: https://www.python.org/
[Mistral]: https://img.shields.io/badge/Mistral_AI-FF7000?style=for-the-badge&logo=mistral&logoColor=white
[Mistral-url]: https://mistral.ai/
[ChromaDB]: https://img.shields.io/badge/ChromaDB-FF6F00?style=for-the-badge&logo=chromadb&logoColor=white
[ChromaDB-url]: https://www.trychroma.com/
[LlamaIndex]: https://img.shields.io/badge/LlamaIndex-00BFFF?style=for-the-badge&logo=llamaindex&logoColor=white
[LlamaIndex-url]: https://www.llamaindex.ai/
[Docker]: https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white
[Docker-url]: https://www.docker.com/

## Third-party code

This repository includes [Document Formatter](https://github.com/art-kors/document-formatter) by Artemii Korsaev, distributed under the MIT license. See the [original license and copyright notice](third-party/document-formatter/LICENSE).

## Локальная разработка, Docker и установщик Windows

### Зависимости (`uv`)
Зависимости управляются через `pyproject.toml` и `uv.lock` (`requirements-docker.txt` удалён):
```sh
uv sync                  # основные зависимости и dev-инструменты (pytest, ruff)
uv sync --extra ml       # опционально: llama-index, sentence-transformers
uv run ruff check .      # линтер
uv run pytest            # тесты
```

### Docker Compose и локальный режим с Ollama
* Базовый режим (Mistral API + локальный FastEmbed):
  ```sh
  cp .env.example .env
  docker compose up --build
  ```
* Полностью локальный чат через Ollama:
  ```sh
  docker compose --profile local-chat up --build
  ```
  Кэш моделей (`fastembed` / HuggingFace) сохраняется в volume `model-cache`.

### Установщик Windows (`.exe`)
* **Сборка через GitHub Actions (с любой ОС):** откройте **Actions -> Build Windows Installer -> Run workflow** и скачайте артефакт `DocumentFormatter-Setup-Windows` (`DocumentFormatter-Setup.exe`).
* **Локальная сборка на Windows** (нужны `uv` и Inno Setup 6):
  ```powershell
  .\packaging\windows\build.ps1
  ```
* После установки приложение запускает локальный сервер на свободном порту (`127.0.0.1:8000+`), открывает браузер автоматически и хранит пользовательские данные и кэш в `%LOCALAPPDATA%\DocumentFormatter`.
