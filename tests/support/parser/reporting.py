"""Читаемый HTML по тем же строкам, которые pytest пишет в CSV."""

from collections import Counter
from html import escape
from urllib.parse import quote

from .catalog import GROUPS

# Названия разделов из app/README.md.
GROUP_TITLES = {
    "A": "Текст внутри абзаца",
    "B": "Картинки и объекты",
    "C": "Таблицы",
    "D": "Разметка страницы",
    "E": "Файлы и источники",
    "F": "Конвейер и правки",
}

STYLE = """
body{font:15px/1.45 system-ui;color:#203147;margin:2rem auto;padding:0 1rem;max-width:1600px}
h1{font-size:2rem;margin-bottom:.25em}h2{margin:1.75em 0 .4em}table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:.45em .65em;border-bottom:1px solid #dce3e8;vertical-align:top}
th{background:#edf2f6}code,pre{white-space:pre-wrap;overflow-wrap:anywhere}
details{max-width:52em}summary{cursor:pointer}dl{display:grid;grid-template-columns:max-content 1fr;gap:.2em .7em}
dt{font-weight:600}dd{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}
.PASS{color:#146242}.FAIL{color:#a02223}.XFAIL,.SKIP{color:#855600}.XPASS{color:#224f90}
a{color:#175693}.numbers{font-variant-numeric:tabular-nums;white-space:nowrap}.wrap{overflow:auto}
"""
SCENARIOS = {
    "test_roundtrip": "Сохранность DOCX",
    "test_extract": "Полнота извлечения",
    "test_known": "Ожидание ТЗ",
    "test_docling": "Разметка Docling",
    "test_edits": "Словарь правок",
    "test_controls": "Спецсимволы",
    "test_shift": "Устаревшие ID",
    "test_rejected": "Отказ чтения",
}


def render(rows):
    def e(value):
        return escape(str(value), quote=True)

    page = [
        '<!doctype html><html lang="ru"><meta charset="utf-8"><title>Проверка DOCX</title>',
        '<meta name="viewport" content="width=device-width, initial-scale=1"><style>'
        + STYLE
        + "</style>",
        "<main><h1>Проверка парсера DOCX</h1>",
        "<p>Нажмите на вид проверки в строке, чтобы увидеть ожидание, наблюдение и метрики. "
        "Колонка RSS показывает выборочный пик памяти процесса и его дочерних процессов в МиБ.</p>",
    ]
    for group in GROUPS:
        selection = [r for r in rows if r["group"] == group]
        if not selection:
            continue
        counts = Counter(r["status"] for r in selection)
        page.append(
            "<h2>"
            + e(f"{group}. {GROUP_TITLES[group]}")
            + "</h2><p>"
            + " · ".join(
                f'<b class="{status}">{counts[status]} {status}</b>'
                for status in ("PASS", "FAIL", "XFAIL", "XPASS", "SKIP")
                if counts[status]
            )
            + '</p><div class="wrap"><table><thead><tr>'
        )
        page.extend(
            "<th>" + s + "</th>"
            for s in (
                "№",
                "Особенность",
                "Вариант",
                "Режим",
                "Статус",
                "Проверка и результат",
                "Время, с",
                "RSS, МиБ",
            )
        )
        page.append("</tr></thead><tbody>")
        for r in selection:
            fn = r["scenario"]
            named = SCENARIOS.get(fn, fn)
            page.append(
                "<tr>"
                + "".join(
                    "<td>" + e(r.get(k, "")) + "</td>"
                    for k in ("case", "title", "variant", "mode")
                )
            )
            page.append(
                f'<td><b class="{e(r["status"])}">{e(r["status"])}</b></td><td><details><summary>{e(named)}</summary><dl>'
            )
            for key, label in [
                ("expected", "Ожидание"),
                ("actual", "Наблюдение"),
                ("level", "Уровень"),
                ("metric", "Метрика"),
                ("hypothesis", "Гипотеза ТЗ"),
                ("check_assets", "check_assets"),
                ("visual", "Рендер"),
            ]:
                if r.get(key):
                    page.append(f"<dt>{label}</dt><dd>{e(r[key])}</dd>")
            page.append("</dl>")
            for key, label in [
                ("details", "JSON сравнения"),
                ("details_md", "Подробный отчёт"),
                ("screenshot", "Снимок расхождения"),
            ]:
                if r.get(key):
                    page.append(f'<a href="{e(quote(r[key]))}">{label}</a> ')
            page.append(
                "</details></td>"
                + "".join(
                    '<td class="numbers">' + e(r.get(k, "")) + "</td>"
                    for k in ("seconds", "rss_peak_mib")
                )
                + "</tr>"
            )
        page.append("</tbody></table></div>")
    page.append("</main></html>")
    return "\n".join(page)
