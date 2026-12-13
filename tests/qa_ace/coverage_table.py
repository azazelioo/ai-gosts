"""Печать карты покрытия по фактическим входам и параметрам pytest."""

from .catalog import ROOT, TITLES, MANUAL, SECTION_BY_CASE, cases, fixture_path


def main():
    lines = [
        "# Карта покрытия A, C и E",
        "",
        "Строки соответствуют нумерации ТЗ. Полные результаты каждого варианта и режима находятся в reports/results.csv.",
        "",
        "| № | Проверяемая особенность | Образцы | Сценарий и критерий |",
        "|---:|---|---|---|",
    ]
    special = {
        1: "Два прогона, extract и отдельная гипотеза о переносе формата первого run.",
        11: "Оба размера, два режима, extract, время и пиковый RSS.",
        38: "Для каждого редактора собственный файл и три проверки.",
        39: "Два прогона и проверка отсутствующих в extract маркеров SDT в теле и колонтитуле.",
        40: "DOCM/DOTX: ожидается отказ диспетчера (KeyError с расширением). Для шифрования и порчи ожидается ошибка чтения без результата. Остальные образцы проходят обычные проверки.",
        41: "Оба режима, extract, время и RSS. Документ размером не менее 100 МиБ, 499 явных разрывов до абзаца.",
    }
    for n in SECTION_BY_CASE:
        title = TITLES[n - 1]
        files = []
        for _, v in cases(n, n):
            p = fixture_path(n, v)
            files.append(
                p.name + (" (ручной)" if (n, v) in MANUAL and not p.exists() else "")
            )
        lines.append(
            f"| {n} | {title} | {', '.join(files)} | {special.get(n, 'Обычный и принудительный прогоны по 7 уровням, независимая сверка извлечения.')} |"
        )
    lines += [
        "",
        "## Ручные образцы",
        "",
        "После добавления образца по указанному пути тест автоматически включается в следующий прогон.",
        "",
    ]
    for (n, v), description in MANUAL.items():
        path = fixture_path(n, v)
        if not path.exists():
            lines.append(f"- № {n}, `{path.relative_to(ROOT)}`. {description}")
    (ROOT / "COVERAGE.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
