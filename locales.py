"""Переводы интерфейса. Ключ — русская строка из кода (как в _("…")), значение — перевод.

Сами переводы разложены по частям бота в файлах loc_*.py (у каждого свои UK и EN), здесь они собираются вместе.
Добавили новую строку в _() — добавьте её в UK и EN того loc_*.py, к чьей части относится модуль (список модулей —
в докстринге каждого файла). tests/test_i18n.py проверит, что ничего не забыто, что {подстановки} совпадают и что
одна строка не переведена в двух файлах. Без перевода бот покажет русский текст."""
import loc_actions
import loc_checks
import loc_menus
import loc_money
import loc_report
import loc_servers
import loc_settings

PARTS = (loc_menus, loc_settings, loc_report, loc_money, loc_servers, loc_checks, loc_actions)

UK: dict[str, str] = {}
EN: dict[str, str] = {}
for _part in PARTS:
    UK.update(_part.UK)
    EN.update(_part.EN)
del _part
