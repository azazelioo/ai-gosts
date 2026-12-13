pytest_plugins = ["tests.parser_support.reporting"]


def pytest_addoption(parser):
    parser.addoption("--visual", action="store_true", help="Сравнить рендер DOCX через LibreOffice")
    parser.addoption("--no-visual", action="store_true", help="Отключить визуальное сравнение DOCX")
