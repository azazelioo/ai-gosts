from .paths import FIXTURES_ROOT

SCENARIO_DIRS = dict(enumerate("""
mixed_formatting
empty_paragraphs
whitespace
tabs_and_breaks
hyperlinks
fields
bookmarks_and_comments
tracked_changes
unicode_and_direction
equations
long_text
image_only
image_and_text
image_wrapping
image_locations
repeated_image
external_image
image_formats
drawing_objects
embedded_objects
image_alt_text
merged_cells
nested_tables
repeating_table_header
adjacent_tables
mixed_table_content
table_formatting
table_in_header
section_settings
page_headers
linked_headers
columns_and_breaks
page_numbering
notes
list_numbering
heading_styles
page_borders
document_origins
content_controls
document_formats
large_document
long_paths
paragraph_edits
literal_whitespace_edits
paragraph_id_shift
parse_determinism
markup_roundtrip
relocated_assets
repeated_save
plain_text_roundtrip
""".split(), start=1))

GROUPS = {
    "A": range(1, 12), "B": range(12, 22), "C": range(22, 29),
    "D": range(29, 38), "E": range(38, 43), "F": range(43, 51),
}
SECTION_BY_CASE = {number: group for group, numbers in GROUPS.items() for number in numbers}

TITLES = """Оформление слов
Пустые и пробельные абзацы
Краевые, двойные и неразрывные пробелы
Табуляция и мягкий перенос
Гиперссылки целиком и между словами
Поля PAGE, DATE, REF, TOC
Закладка и диапазон комментария
Вставки и удаления с историей
Unicode и направление письма
Встроенная формула OMML
Длинный абзац и много абзацев
Только рисунок
Рисунок до, между и после слов
Встроенное и плавающее изображение
Рисунок в верхнем колонтитуле, ячейке и водяной знак
Повторное использование изображения
Связанный внешний рисунок
EMF, WMF, SVG и GIF
Текстовое поле, фигура и WordArt
Книга Excel, диаграмма и SmartArt
Альтернативный текст
Горизонтальное и вертикальное объединение
Три уровня вложенности таблиц
Многостраничная таблица с повтором шапки
Смежные таблицы на границах тела
Несколько абзацев, список и рисунок в ячейке
Направление текста, заливка, границы и ширина
Таблица в колонтитуле
Ориентация, размеры и поля разделов
Общие, первые и чётные колонтитулы
Связанный и пустой колонтитул
Колонки и разрывы
Начало и формат нумерации страниц
Обычная и концевая сноски
Многоуровневая нумерация с продолжением
Заголовки 1–9, наследование стиля и тема
Рамка страницы и подложка
Происхождение документа
Content controls в теле и колонтитуле
Контейнеры, защита и граничные файлы
100 МиБ и 500 страниц
Кириллица, пробелы и длинный путь
Пустые, лишние, частичные и стирающие правки
Запись табуляции и переноса
Сдвиг позиционных ID после вставки
Детерминированность parse
Markdown после save/load
Перенос разметки с изображениями
Два последовательных save
Простой текст без таблиц и картинок""".splitlines()
VARIANTS = {
    11: ["long", "many"],
    38: ["python-docx", "libreoffice", "google-docs", "docx-js", "pages"],
    40: ["docm", "dotx", "protected", "encrypted", "corrupt", "empty", "picture"],
}
MANUAL = {
    (38, "google-docs"): "Создать абзац и таблицу в Google Docs и скачать как DOCX.",
    (38, "pages"): "Создать текст и таблицу в Pages и экспортировать в Word.",
}


def fixture_path(n, variant="base"):
    directory = FIXTURES_ROOT / SCENARIO_DIRS[n]
    suffix = {"docm": "docm", "dotx": "dotx"}.get(variant, "docx")
    if n == 42:
        return directory.joinpath(
            *(["Длинный каталог с пробелами"] * 6), "Отчёт студента.docx"
        )
    return directory / f"{n:02d}-{variant}.{suffix}"


def catalogued_fixtures():
    return [
        (number, variant)
        for number in (*range(1, 12), *range(22, 29), *range(38, 43))
        for variant in VARIANTS.get(number, ["base"])
    ]


def case_id(case):
    number, variant = case
    return f"{SECTION_BY_CASE[number]}-{number:02d}-{variant}"


def roundtrip_documents():
    return [
        (number, path)
        for number in (*range(12, 22), *range(29, 38), *range(43, 51))
        for path in sorted((FIXTURES_ROOT / SCENARIO_DIRS[number]).rglob("*.docx"))
    ]
