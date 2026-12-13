from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures"
REPORT = ROOT / "test-results" / "qa_ace"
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
    18: ["emf", "wmf", "svg", "gif"],
    20: ["excel", "chart", "smartart"],
    38: ["python-docx", "libreoffice", "google-docs", "docx-js", "pages"],
    40: ["docm", "dotx", "protected", "encrypted", "corrupt", "empty", "picture"],
    43: ["empty", "unknown", "partial", "erase"],
}
MANUAL = {
    (38, "google-docs"): "Создать абзац и таблицу в Google Docs и скачать как DOCX.",
    (38, "pages"): "Создать текст и таблицу в Pages и экспортировать в Word.",
}


def fixture_path(n, variant="base"):
    suffix = {"docm": "docm", "dotx": "dotx"}.get(variant, "docx")
    if n == 42:
        return FIX.joinpath(
            *(["Длинный каталог с пробелами"] * 6), "Отчёт студента.docx"
        )
    return FIX / f"{n:02d}-{variant}.{suffix}"

SECTIONS = {"A": range(1, 12), "C": range(22, 29), "E": range(38, 43)}
SECTION_BY_CASE = {number: section for section, numbers in SECTIONS.items() for number in numbers}


def cases(start, end):
    return [
        (number, variant)
        for number in SECTION_BY_CASE
        if start <= number <= end
        for variant in VARIANTS.get(number, ["base"])
    ]


def case_id(case):
    number, variant = case
    return f"{SECTION_BY_CASE[number]}-{number:02d}-{variant}"
