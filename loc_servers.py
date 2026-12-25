"""Переводы: Другие серверы, очистка, сеть и тест скорости (remote, remote_menu, fleet, cleanup, network, speedtest).

Ключ — русская строка из кода, значение — перевод. Собираются в locales.py."""

UK = {
    "оценить не удалось: {out}":
        "оцінити не вдалося: {out}",
    "очистка места":
        "очищення місця",
    "🧹 <b>Очистить место?</b>\nУдалятся неиспользуемые Docker-образы и кэш сборки, журнал systemd сократится до 200 МБ, очистится кэш apt. Контейнеры и их данные не трогаются.\n\nСколько можно освободить:\n<pre>{escape}</pre>":
        "🧹 <b>Звільнити місце?</b>\nБуде видалено невикористовувані Docker-образи та кеш збирання, журнал systemd скоротиться до 200 МБ, очиститься кеш apt. Контейнери та їхні дані не зачіпаються.\n\nСкільки можна звільнити:\n<pre>{escape}</pre>",
    "⏱ Аптайм: {fmt_duration}":
        "⏱ Аптайм: {fmt_duration}",
    "🧠 CPU: {cpu:.0f}% ({cpu_count} ядер)":
        "🧠 CPU: {cpu:.0f}% ({cpu_count} ядер)",
    "💾 RAM: {percent:.0f}% ({fmt_bytes} из {fmt_bytes2})":
        "💾 RAM: {percent:.0f}% ({fmt_bytes} з {fmt_bytes2})",
    "🗄 Диск {path}: {percent:.0f}% (свободно {fmt_bytes})":
        "🗄 Диск {path}: {percent:.0f}% (вільно {fmt_bytes})",
    "🌐 Сеть: ↓ {fmt_bytes} ↑ {fmt_bytes2}":
        "🌐 Мережа: ↓ {fmt_bytes} ↑ {fmt_bytes2}",
    "🔝 <b>Топ-{n} процессов по {title}</b>":
        "🔝 <b>Топ-{n} процесів за {title}</b>",
    "<pre>  CPU%  RAM%    PID  Имя":
        "<pre>  CPU%  RAM%    PID  Ім'я",
    "🔁 Служба {name} упала, systemd перезапустил её (всего {n})":
        "🔁 Служба {name} впала, systemd перезапустив її (усього {n})",
    "🚀 Служба {name} перезапущена вручную или обновлена":
        "🚀 Службу {name} перезапущено вручну або оновлено",
    "⚙️ <b>Службы и процессы</b>":
        "⚙️ <b>Служби та процеси</b>",
    "{icon} служба {escape}: {escape2}":
        "{icon} служба {escape}: {escape2}",
    "{v} контейнер {escape}: {escape2}{escape3}":
        "{v} контейнер {escape}: {escape2}{escape3}",
    "Список пуст. Добавьте services / processes в config.yaml.":
        "Список порожній. Додайте services / processes у config.yaml.",
    "{label}: {value:.0f}% (порог {limit}%)":
        "{label}: {value:.0f}% (поріг {limit}%)",
    "🔥 Высокая загрузка CPU":
        "🔥 Високе навантаження CPU",
    "💾 Мало свободной памяти, RAM":
        "💾 Мало вільної пам'яті, RAM",
    "🔁 Активный swap":
        "🔁 Активний swap",
    "🗄 Заканчивается место на {path}":
        "🗄 Закінчується місце на {path}",
    "❌ Служба {svc} не работает ({st})":
        "❌ Служба {svc} не працює ({st})",
    "❌ Docker не отвечает: состояние контейнеров неизвестно":
        "❌ Docker не відповідає: стан контейнерів невідомий",
    "❌ Контейнер {c} не работает ({st})":
        "❌ Контейнер {c} не працює ({st})",
    "❌ Контейнер {c} работает, но завис или не в порядке (healthcheck)":
        "❌ Контейнер {c} працює, але завис або несправний (healthcheck)",
    "🚀 Деплой: {name} перезапущен с новой версией":
        "🚀 Деплой: {name} перезапущено з новою версією",
    " (автоперезапуск Docker, всего {restarts})":
        " (автоперезапуск Docker, усього {restarts})",
    "🔁 Контейнер {name} перезапустился{extra}":
        "🔁 Контейнер {name} перезапустився{extra}",
    "🌐 Сетевые ошибки в логах {name}: {len} строк{when}. Похоже на сбой связи, а не на ошибку в коде.\n{sample}":
        "🌐 Мережеві помилки в логах {name}: {len} рядків{when}. Схоже на збій зв'язку, а не на помилку в коді.\n{sample}",
    "⚠️ Ошибки в логах {name}: {len} строк\n{sample}":
        "⚠️ Помилки в логах {name}: {len} рядків\n{sample}",
    "🌐 <b>Сеть и диск</b>":
        "🌐 <b>Мережа і диск</b>",
    "{escape}: ↓ {fmt_bytes}/с ↑ {fmt_bytes2}/с":
        "{escape}: ↓ {fmt_bytes}/с ↑ {fmt_bytes2}/с",
    "за сутки":
        "за добу",
    "за неделю":
        "за тиждень",
    "Трафик {title}: ↓ {fmt_bytes} ↑ {fmt_bytes2}":
        "Трафік {title}: ↓ {fmt_bytes} ↑ {fmt_bytes2}",
    "\nБольше всего соединений:":
        "\nНайбільше з'єднань:",
    "\nДиск по процессам: помощник не обновлён":
        "\nДиск за процесами: помічник не оновлено",
    "\nДиск сейчас (чтение / запись в секунду):":
        "\nДиск зараз (читання / запис за секунду):",
    "\nДиск сейчас: никто не читает и не пишет":
        "\nДиск зараз: ніхто не читає і не пише",
    "Inode на {escape}: {pct:.0f}%":
        "Inode на {escape}: {pct:.0f}%",
    "с нового IP":
        "з нової IP",
    "🔐 Вход по SSH: {user} {tag} {ip} ({method})":
        "🔐 Вхід по SSH: {user} {tag} {ip} ({method})",
    "🛡 Подбор пароля по SSH: {total} неудачных попыток за 10 мин. Чаще всего: {top}":
        "🛡 Підбір пароля по SSH: {total} невдалих спроб за 10 хв. Найчастіше: {top}",
    "🚪 Новый открытый наружу порт: {p}":
        "🚪 Новий відкритий назовні порт: {p}",
    " и др.":
        " та ін.",
    "🩹 Доступны обновления безопасности Ubuntu: {len} ({names})":
        "🩹 Доступні оновлення безпеки Ubuntu: {len} ({names})",
    '⏳ Сейчас идёт установка обновлений.':
        '⏳ Зараз триває встановлення оновлень.',
    '…и ещё {n}':
        '…і ще {n}',
    "нет ответа за {n} с":
        "немає відповіді за {n} с",
    "агент ответил не JSON":
        "агент відповів не JSON",
    "📡 Сервер недоступен целиком (порт SSH закрыт): {err}":
        "📡 Сервер недоступний повністю (порт SSH закритий): {err}",
    "🤖 Агент не отвечает, но сервер доступен (порт SSH открыт): {err}":
        "🤖 Агент не відповідає, але сервер доступний (порт SSH відкритий): {err}",
    "📡 Нет связи: {err}":
        "📡 Немає зв'язку: {err}",
    "Данных ещё нет: первая проверка через минуту":
        "Даних ще немає: перша перевірка за хвилину",
    "🕑 Данные {n} с назад":
        "🕑 Дані {n} с тому",
    "Других серверов нет. Добавьте remote_servers в config.yaml (см. README).":
        "Інших серверів немає. Додайте remote_servers у config.yaml (див. README).",
    "🛡 Неудачных входов по SSH за час: {n}":
        "🛡 Невдалих входів по SSH за годину: {n}",
    "🚫 fail2ban: заблокировано сейчас {banned}, всего {total}":
        "🚫 fail2ban: заблоковано зараз {banned}, усього {total}",
    "🚪 Порты из интернета: {ports}":
        "🚪 Порти з інтернету: {ports}",
    "🔒 Только через Tailscale: {ports}":
        "🔒 Лише через Tailscale: {ports}",
    "нет":
        "немає",
    "⚙️ Служебные порты: {ports}":
        "⚙️ Службові порти: {ports}",
    "🔒 Новый порт, доступен только через Tailscale: {p}":
        "🔒 Новий порт, доступний лише через Tailscale: {p}",
    "🚪 Порты: не удалось проверить":
        "🚪 Порти: не вдалося перевірити",
    "🚪 Порты наружу: {ports}":
        "🚪 Порти назовні: {ports}",
    "🧰 <b>Действия</b>\nКаждое действие нужно подтвердить. Службы перезапускаются только из списка /etc/monitor-agent/allowed-services на том сервере.":
        "🧰 <b>Дії</b>\nКожну дію потрібно підтвердити. Служби перезапускаються лише зі списку /etc/monitor-agent/allowed-services на тому сервері.",
    "🚫 Заблокировать <b>{ip}</b> на сервере {name} (fail2ban)?":
        "🚫 Заблокувати <b>{ip}</b> на сервері {name} (fail2ban)?",
    "📦 Установить на {name}: {what}?":
        "📦 Встановити на {name}: {what}?",
    "неверная цель: {target}":
        "неправильна ціль: {target}",
    "сеть":
        "мережа",
    "🕒 Часы сервера спешат на {n} с относительно главного":
        "🕒 Годинник сервера поспішає на {n} с відносно головного",
    "🕒 Часы сервера отстают на {n} с от главного":
        "🕒 Годинник сервера відстає на {n} с від головного",
    'Чьи логи показать на {name}? Или /logs {name} имя':
        "Чиї логи показати на {name}? Або /logs {name} ім'я",
    "🚫 Бот пока никого не блокировал.\nЗаблокировать вручную: <code>/ban IP {name}</code>":
        "🚫 Бот поки нікого не блокував.\nЗаблокувати вручну: <code>/ban IP {name}</code>",
    "агент на сервере не обновлён":
        "агент на сервері не оновлено",
    "Список процессов устарел, откройте его заново":
        "Список процесів застарів, відкрийте його знову",
    "Это системный процесс, его останавливать нельзя":
        "Це системний процес, його не можна зупиняти",
    "Процесс получит просьбу завершиться и может закрыться не сразу. Службу или контейнер сервер может запустить снова сам.":
        "Процес отримає прохання завершитися і може закритися не одразу. Службу або контейнер сервер може запустити знову сам.",
    "⛔ Остановить процесс <b>{escape}</b> (PID {pid})?":
        "⛔ Зупинити процес <b>{escape}</b> (PID {pid})?",
    "🔄 Ещё раз":
        "🔄 Ще раз",
    "{v} Мбит/с":
        "{v} Мбіт/с",
    "🚀 <b>Скорость · {name}</b>":
        "🚀 <b>Швидкість · {name}</b>",
    "До {where}":
        "До {where}",
    "📶 Пинг: {ping} мс (разброс {jit} мс)":
        "📶 Пінг: {ping} мс (розкид {jit} мс)",
    "Трафик теста: {size}":
        "Трафік тесту: {size}",
    "⬇️ Загрузка":
        "⬇️ Завантаження",
    "⬆️ Отдача":
        "⬆️ Віддача",
    "тест уже идёт, подождите":
        "тест уже йде, зачекайте",
    "{host} не ответил: {err}":
        "{host} не відповів: {err}",
    "До чего мерить? Cloudflare меряет пинг, загрузку и отдачу, остальные — пинг и загрузку тестового файла. Около 30 секунд и до 140 МБ трафика.\nСвой список — <code>speed_targets</code> в config.yaml.":
        "До чого міряти? Cloudflare міряє пінг, завантаження і віддачу, решта — пінг і завантаження тестового файлу. Близько 30 секунд і до 140 МБ трафіку.\nСвій список — <code>speed_targets</code> у config.yaml.",
    "🚀 <b>Тест скорости · {name}</b>":
        "🚀 <b>Тест швидкості · {name}</b>",
    "🚀 Меряю скорость на {name} до {target}… Около 30 секунд.":
        "🚀 Вимірюю швидкість на {name} до {target}… Близько 30 секунд.",
    "🎯 Другая цель":
        "🎯 Інша ціль",
    "⬆️ Отдачу меряет только Cloudflare":
        "⬆️ Віддачу міряє лише Cloudflare",
    'Docker':
        'Docker',
    'Выбрано: ≈ {size}':
        'Вибрано: ≈ {size}',
    'Не трогаются: резервные копии ботов и баз (/var/backups, папки копий, копии монитора), контейнеры, тома и их данные, текущие логи.':
        'Не чіпаються: резервні копії ботів і баз (/var/backups, теки копій, копії монітора), контейнери, томи та їхні дані, поточні логи.',
    'Ничего не выбрано':
        'Нічого не вибрано',
    'Освобождено: {size}':
        'Звільнено: {size}',
    'Отмеченное ✅ уберётся после подтверждения:':
        'Позначене ✅ буде прибрано після підтвердження:',
    'Список устарел, пересчитайте':
        'Список застарів, перерахуйте',
    'журнал':
        'журнал',
    'кэш apt':
        'кеш apt',
    'ненужные пакеты':
        'непотрібні пакети',
    'нечего убирать':
        'нічого прибирати',
    'образов: {n}':
        'образів: {n}',
    'очистка: {what}':
        'очищення: {what}',
    'пакетов: {n}':
        'пакетів: {n}',
    'сейчас {size}':
        'зараз {size}',
    'старые копии':
        'старі копії',
    'старые логи':
        'старі логи',
    'файлов и папок: {n}':
        'файлів і тек: {n}',
    'файлов: {n}':
        'файлів: {n}',
    '⌛ Список устарел, пересчитайте':
        '⌛ Список застарів, перерахуйте',
    '🐳 Docker: образы без тега и кэш сборки':
        '🐳 Docker: образи без тегу та кеш збірки',
    '📜 Журнал systemd сверх 200 МБ':
        '📜 Журнал systemd понад 200 МБ',
    '📦 Кэш пакетов apt':
        '📦 Кеш пакетів apt',
    '🔄 Пересчитать':
        '🔄 Перерахувати',
    '🗂 Старые копии .bak-* (две новые остаются)':
        '🗂 Старі копії .bak-* (дві нові залишаються)',
    '🗒 Старые логи и отчёты о сбоях (старше 7 дней)':
        '🗒 Старі логи та звіти про збої (старші за 7 днів)',
    '🧩 Ненужные пакеты и старые ядра (apt autoremove)':
        '🧩 Непотрібні пакети та старі ядра (apt autoremove)',
    '🧹 <b>Очистить на {name}?</b>\n{what}\nОсвободится ≈ {size}. Удаляется то, что найдётся заново в момент очистки; резервные копии ботов не трогаются.':
        '🧹 <b>Очистити на {name}?</b>\n{what}\nЗвільниться ≈ {size}. Видаляється те, що знайдеться заново в момент очищення; резервні копії ботів не чіпаються.',
    '🧹 <b>Очистка · {name}</b>':
        '🧹 <b>Очищення · {name}</b>',
    '🧹 <b>Очистка от мусора</b>\nНа каком сервере? Сначала покажу, что и сколько можно убрать.':
        '🧹 <b>Очищення від сміття</b>\nНа якому сервері? Спершу покажу, що і скільки можна прибрати.',
    '🧹 Не удалось посчитать мусор: {err}':
        '🧹 Не вдалося порахувати сміття: {err}',
    '🧹 Очистить выбранное':
        '🧹 Очистити вибране',
    '⬆️ Обновления':
        '⬆️ Оновлення',
    '⬆️ Обновления серверов':
        '⬆️ Оновлення серверів',
    '⬆️ Все серверы':
        '⬆️ Усі сервери',
    '⬆️ <b>Обновления серверов</b>':
        '⬆️ <b>Оновлення серверів</b>',
    'apt недоступен или не ответил':
        'apt недоступний або не відповів',
    'агент не ответил':
        'агент не відповів',
    '🛡 Безопасность на всех ({n})':
        '🛡 Безпека на всіх ({n})',
    '⬆️ Всё на всех ({n})':
        '⬆️ Усе на всіх ({n})',
    '🔄 Перезагрузить {name}':
        '🔄 Перезавантажити {name}',
    '🐧 Новое ядро: {names}':
        '🐧 Нове ядро: {names}',
    '⏸ apt держит: {names}':
        '⏸ apt утримує: {names}',
    'Кнопками это не ставится, нужно вручную: apt full-upgrade':
        'Кнопками це не встановлюється, потрібно вручну: apt full-upgrade',
    '⏸ Ubuntu пока отложила: {names}':
        '⏸ Ubuntu поки відклала: {names}',
    '⚠️ Осталось поставить вручную: {n}':
        '⚠️ Залишилося встановити вручну: {n}',
    '🛡 Безопасность ({n})':
        '🛡 Безпека ({n})',
    '⬆️ Все ({n})':
        '⬆️ Усі ({n})',
    '🛡 — обновления безопасности. Установка — после подтверждения; сервер сам не перезагружается.':
        '🛡 — оновлення безпеки. Встановлення — після підтвердження; сервер сам не перезавантажується.',
    '📦 <b>Установить {what} на всех серверах?</b>':
        '📦 <b>Встановити {what} на всіх серверах?</b>',
    '⏭ {name}: пропущу, {why}':
        '⏭ {name}: пропущу, {why}',
    'Установка пойдёт одновременно, обычно 1–5 минут; итог по каждому серверу придёт отдельным сообщением. Службы на обновлённых библиотеках (Docker с контейнерами, сам бот) могут перезапуститься. Серверы сами не перезагружаются.':
        'Встановлення піде одночасно, зазвичай 1–5 хвилин; підсумок по кожному серверу прийде окремим повідомленням. Служби на оновлених бібліотеках (Docker з контейнерами, сам бот) можуть перезапуститися. Сервери самі не перезавантажуються.',
    '✅ {name}: установка запущена':
        '✅ {name}: встановлення запущено',
    'Итог по каждому серверу придёт отдельным сообщением.':
        'Підсумок по кожному серверу прийде окремим повідомленням.',
    '✅ Установка ({what}) завершена':
        '✅ Встановлення ({what}) завершено',
    'ни один пакет не обновился, подробности на сервере: {path}':
        'жоден пакет не оновився, подробиці на сервері: {path}',
    '⚠️ Не дождался итога установки обновлений ({what}): проверьте сервер':
        '⚠️ Не дочекався підсумку встановлення оновлень ({what}): перевірте сервер',
    'установка обновлений на всех серверах: {what} ({names})':
        'встановлення оновлень на всіх серверах: {what} ({names})',
}

EN = {
    "оценить не удалось: {out}":
        "could not estimate: {out}",
    "очистка места":
        "disk cleanup",
    "🧹 <b>Очистить место?</b>\nУдалятся неиспользуемые Docker-образы и кэш сборки, журнал systemd сократится до 200 МБ, очистится кэш apt. Контейнеры и их данные не трогаются.\n\nСколько можно освободить:\n<pre>{escape}</pre>":
        "🧹 <b>Free up space?</b>\nUnused Docker images and build cache will be removed, the systemd journal will shrink to 200 MB, and the apt cache will be cleared. Containers and their data are not touched.\n\nHow much can be freed:\n<pre>{escape}</pre>",
    "⏱ Аптайм: {fmt_duration}":
        "⏱ Uptime: {fmt_duration}",
    "🧠 CPU: {cpu:.0f}% ({cpu_count} ядер)":
        "🧠 CPU: {cpu:.0f}% ({cpu_count} cores)",
    "💾 RAM: {percent:.0f}% ({fmt_bytes} из {fmt_bytes2})":
        "💾 RAM: {percent:.0f}% ({fmt_bytes} of {fmt_bytes2})",
    "🗄 Диск {path}: {percent:.0f}% (свободно {fmt_bytes})":
        "🗄 Disk {path}: {percent:.0f}% ({fmt_bytes} free)",
    "🌐 Сеть: ↓ {fmt_bytes} ↑ {fmt_bytes2}":
        "🌐 Network: ↓ {fmt_bytes} ↑ {fmt_bytes2}",
    "🔝 <b>Топ-{n} процессов по {title}</b>":
        "🔝 <b>Top {n} processes by {title}</b>",
    "<pre>  CPU%  RAM%    PID  Имя":
        "<pre>  CPU%  RAM%    PID  Name",
    "🔁 Служба {name} упала, systemd перезапустил её (всего {n})":
        "🔁 Service {name} crashed, systemd restarted it (total {n})",
    "🚀 Служба {name} перезапущена вручную или обновлена":
        "🚀 Service {name} was restarted manually or updated",
    "⚙️ <b>Службы и процессы</b>":
        "⚙️ <b>Services and processes</b>",
    "{icon} служба {escape}: {escape2}":
        "{icon} service {escape}: {escape2}",
    "{v} контейнер {escape}: {escape2}{escape3}":
        "{v} container {escape}: {escape2}{escape3}",
    "Список пуст. Добавьте services / processes в config.yaml.":
        "The list is empty. Add services / processes to config.yaml.",
    "{label}: {value:.0f}% (порог {limit}%)":
        "{label}: {value:.0f}% (threshold {limit}%)",
    "🔥 Высокая загрузка CPU":
        "🔥 High CPU load",
    "💾 Мало свободной памяти, RAM":
        "💾 Low free memory, RAM",
    "🔁 Активный swap":
        "🔁 Active swap",
    "🗄 Заканчивается место на {path}":
        "🗄 Running out of space on {path}",
    "❌ Служба {svc} не работает ({st})":
        "❌ Service {svc} is not running ({st})",
    "❌ Docker не отвечает: состояние контейнеров неизвестно":
        "❌ Docker is not responding: container state is unknown",
    "❌ Контейнер {c} не работает ({st})":
        "❌ Container {c} is not running ({st})",
    "❌ Контейнер {c} работает, но завис или не в порядке (healthcheck)":
        "❌ Container {c} is running but hung or unhealthy (healthcheck)",
    "🚀 Деплой: {name} перезапущен с новой версией":
        "🚀 Deploy: {name} restarted with a new version",
    " (автоперезапуск Docker, всего {restarts})":
        " (Docker auto-restart, {restarts} in total)",
    "🔁 Контейнер {name} перезапустился{extra}":
        "🔁 Container {name} restarted{extra}",
    "🌐 Сетевые ошибки в логах {name}: {len} строк{when}. Похоже на сбой связи, а не на ошибку в коде.\n{sample}":
        "🌐 Network errors in {name} logs: {len} lines{when}. Looks like a connection failure, not a bug in the code.\n{sample}",
    "⚠️ Ошибки в логах {name}: {len} строк\n{sample}":
        "⚠️ Errors in {name} logs: {len} lines\n{sample}",
    "🌐 <b>Сеть и диск</b>":
        "🌐 <b>Network & disk</b>",
    "{escape}: ↓ {fmt_bytes}/с ↑ {fmt_bytes2}/с":
        "{escape}: ↓ {fmt_bytes}/s ↑ {fmt_bytes2}/s",
    "за сутки":
        "for the day",
    "за неделю":
        "for the week",
    "Трафик {title}: ↓ {fmt_bytes} ↑ {fmt_bytes2}":
        "Traffic {title}: ↓ {fmt_bytes} ↑ {fmt_bytes2}",
    "\nБольше всего соединений:":
        "\nMost connections:",
    "\nДиск по процессам: помощник не обновлён":
        "\nDisk by process: the helper is not updated",
    "\nДиск сейчас (чтение / запись в секунду):":
        "\nDisk now (read / write per second):",
    "\nДиск сейчас: никто не читает и не пишет":
        "\nDisk now: nobody is reading or writing",
    "Inode на {escape}: {pct:.0f}%":
        "Inodes on {escape}: {pct:.0f}%",
    "с нового IP":
        "from a new IP",
    "🔐 Вход по SSH: {user} {tag} {ip} ({method})":
        "🔐 SSH login: {user} {tag} {ip} ({method})",
    "🛡 Подбор пароля по SSH: {total} неудачных попыток за 10 мин. Чаще всего: {top}":
        "🛡 SSH password guessing: {total} failed attempts in 10 min. Most frequent: {top}",
    "🚪 Новый открытый наружу порт: {p}":
        "🚪 New port open to the outside: {p}",
    " и др.":
        " and more",
    "🩹 Доступны обновления безопасности Ubuntu: {len} ({names})":
        "🩹 Ubuntu security updates available: {len} ({names})",
    '⏳ Сейчас идёт установка обновлений.':
        '⏳ An upgrade is running now.',
    '…и ещё {n}':
        '…and {n} more',
    "нет ответа за {n} с":
        "no answer in {n} s",
    "агент ответил не JSON":
        "the agent did not answer with JSON",
    "📡 Сервер недоступен целиком (порт SSH закрыт): {err}":
        "📡 Server is unreachable (SSH port closed): {err}",
    "🤖 Агент не отвечает, но сервер доступен (порт SSH открыт): {err}":
        "🤖 Agent is not responding, but the server is up (SSH port open): {err}",
    "📡 Нет связи: {err}":
        "📡 No connection: {err}",
    "Данных ещё нет: первая проверка через минуту":
        "No data yet: the first check runs within a minute",
    "🕑 Данные {n} с назад":
        "🕑 Data from {n} s ago",
    "Других серверов нет. Добавьте remote_servers в config.yaml (см. README).":
        "No other servers. Add remote_servers to config.yaml (see README).",
    "🛡 Неудачных входов по SSH за час: {n}":
        "🛡 Failed SSH logins in the last hour: {n}",
    "🚫 fail2ban: заблокировано сейчас {banned}, всего {total}":
        "🚫 fail2ban: banned now {banned}, total {total}",
    "🚪 Порты из интернета: {ports}":
        "🚪 Ports open to the internet: {ports}",
    "🔒 Только через Tailscale: {ports}":
        "🔒 Tailscale only: {ports}",
    "нет":
        "none",
    "⚙️ Служебные порты: {ports}":
        "⚙️ System ports: {ports}",
    "🔒 Новый порт, доступен только через Tailscale: {p}":
        "🔒 New port, reachable only via Tailscale: {p}",
    "🚪 Порты: не удалось проверить":
        "🚪 Ports: could not check",
    "🚪 Порты наружу: {ports}":
        "🚪 Public ports: {ports}",
    "🧰 <b>Действия</b>\nКаждое действие нужно подтвердить. Службы перезапускаются только из списка /etc/monitor-agent/allowed-services на том сервере.":
        "🧰 <b>Actions</b>\nEvery action needs confirmation. Services can be restarted only from /etc/monitor-agent/allowed-services on that server.",
    "🚫 Заблокировать <b>{ip}</b> на сервере {name} (fail2ban)?":
        "🚫 Block <b>{ip}</b> on server {name} (fail2ban)?",
    "📦 Установить на {name}: {what}?":
        "📦 Install on {name}: {what}?",
    "неверная цель: {target}":
        "invalid target: {target}",
    "сеть":
        "network",
    "🕒 Часы сервера спешат на {n} с относительно главного":
        "🕒 Server clock is {n} s ahead of the main server",
    "🕒 Часы сервера отстают на {n} с от главного":
        "🕒 Server clock is {n} s behind the main server",
    "Чьи логи показать на {name}? Или /logs {name} имя":
        "Whose logs to show on {name}? Or /logs {name} name",
    '🚫 Бот пока никого не блокировал.\nЗаблокировать вручную: <code>/ban IP {name}</code>':
        "🚫 The bot hasn't blocked anyone yet.\nBlock manually: <code>/ban IP {name}</code>",
    "агент на сервере не обновлён":
        "the agent on the server is outdated",
    "Список процессов устарел, откройте его заново":
        "The process list is out of date, open it again",
    "Это системный процесс, его останавливать нельзя":
        "This is a system process, it can't be stopped",
    "Процесс получит просьбу завершиться и может закрыться не сразу. Службу или контейнер сервер может запустить снова сам.":
        "The process will be asked to exit and may not close at once. The server may start a service or container again by itself.",
    "⛔ Остановить процесс <b>{escape}</b> (PID {pid})?":
        "⛔ Stop process <b>{escape}</b> (PID {pid})?",
    "🔄 Ещё раз":
        "🔄 Again",
    "{v} Мбит/с":
        "{v} Mbit/s",
    "🚀 <b>Скорость · {name}</b>":
        "🚀 <b>Speed · {name}</b>",
    "До {where}":
        "To {where}",
    "📶 Пинг: {ping} мс (разброс {jit} мс)":
        "📶 Ping: {ping} ms (jitter {jit} ms)",
    "Трафик теста: {size}":
        "Test traffic: {size}",
    "⬇️ Загрузка":
        "⬇️ Download",
    "⬆️ Отдача":
        "⬆️ Upload",
    "тест уже идёт, подождите":
        "a test is already running, please wait",
    "{host} не ответил: {err}":
        "{host} did not respond: {err}",
    "До чего мерить? Cloudflare меряет пинг, загрузку и отдачу, остальные — пинг и загрузку тестового файла. Около 30 секунд и до 140 МБ трафика.\nСвой список — <code>speed_targets</code> в config.yaml.":
        "Measure to what? Cloudflare measures ping, download and upload; the others measure ping and the download of a test file. About 30 seconds and up to 140 MB of traffic.\nYour own list: <code>speed_targets</code> in config.yaml.",
    "🚀 <b>Тест скорости · {name}</b>":
        "🚀 <b>Speed test · {name}</b>",
    "🚀 Меряю скорость на {name} до {target}… Около 30 секунд.":
        "🚀 Measuring speed on {name} to {target}… About 30 seconds.",
    "🎯 Другая цель":
        "🎯 Another target",
    "⬆️ Отдачу меряет только Cloudflare":
        "⬆️ Only Cloudflare measures upload",
    'Docker':
        'Docker',
    'Выбрано: ≈ {size}':
        'Selected: ≈ {size}',
    'Не трогаются: резервные копии ботов и баз (/var/backups, папки копий, копии монитора), контейнеры, тома и их данные, текущие логи.':
        'Not touched: bot and database backups (/var/backups, backup folders, monitor backups), containers, volumes and their data, current logs.',
    'Ничего не выбрано':
        'Nothing selected',
    'Освобождено: {size}':
        'Freed: {size}',
    'Отмеченное ✅ уберётся после подтверждения:':
        'Items marked ✅ will be removed after confirmation:',
    'Список устарел, пересчитайте':
        'The list is outdated, rescan',
    'журнал':
        'journal',
    'кэш apt':
        'apt cache',
    'ненужные пакеты':
        'unneeded packages',
    'нечего убирать':
        'nothing to remove',
    'образов: {n}':
        'images: {n}',
    'очистка: {what}':
        'cleanup: {what}',
    'пакетов: {n}':
        'packages: {n}',
    'сейчас {size}':
        'now {size}',
    'старые копии':
        'old copies',
    'старые логи':
        'old logs',
    'файлов и папок: {n}':
        'files and folders: {n}',
    'файлов: {n}':
        'files: {n}',
    '⌛ Список устарел, пересчитайте':
        '⌛ The list is outdated, rescan',
    '🐳 Docker: образы без тега и кэш сборки':
        '🐳 Docker: untagged images and build cache',
    '📜 Журнал systemd сверх 200 МБ':
        '📜 systemd journal above 200 MB',
    '📦 Кэш пакетов apt':
        '📦 apt package cache',
    '🔄 Пересчитать':
        '🔄 Rescan',
    '🗂 Старые копии .bak-* (две новые остаются)':
        '🗂 Old .bak-* copies (two newest are kept)',
    '🗒 Старые логи и отчёты о сбоях (старше 7 дней)':
        '🗒 Old logs and crash reports (older than 7 days)',
    '🧩 Ненужные пакеты и старые ядра (apt autoremove)':
        '🧩 Unneeded packages and old kernels (apt autoremove)',
    '🧹 <b>Очистить на {name}?</b>\n{what}\nОсвободится ≈ {size}. Удаляется то, что найдётся заново в момент очистки; резервные копии ботов не трогаются.':
        '🧹 <b>Clean up {name}?</b>\n{what}\nAbout {size} will be freed. Whatever is found again at cleanup time is removed; bot backups are not touched.',
    '🧹 <b>Очистка · {name}</b>':
        '🧹 <b>Cleanup · {name}</b>',
    '🧹 <b>Очистка от мусора</b>\nНа каком сервере? Сначала покажу, что и сколько можно убрать.':
        '🧹 <b>Junk cleanup</b>\nWhich server? First I will show what can be removed and how much.',
    '🧹 Не удалось посчитать мусор: {err}':
        '🧹 Could not scan for junk: {err}',
    '🧹 Очистить выбранное':
        '🧹 Clean selected',
    '⬆️ Обновления':
        '⬆️ Updates',
    '⬆️ Обновления серверов':
        '⬆️ Server updates',
    '⬆️ Все серверы':
        '⬆️ All servers',
    '⬆️ <b>Обновления серверов</b>':
        '⬆️ <b>Server updates</b>',
    'apt недоступен или не ответил':
        'apt is unavailable or did not respond',
    'агент не ответил':
        'the agent did not respond',
    '🛡 Безопасность на всех ({n})':
        '🛡 Security on all ({n})',
    '⬆️ Всё на всех ({n})':
        '⬆️ Everything on all ({n})',
    '🔄 Перезагрузить {name}':
        '🔄 Reboot {name}',
    '🐧 Новое ядро: {names}':
        '🐧 New kernel: {names}',
    '⏸ apt держит: {names}':
        '⏸ Kept back by apt: {names}',
    'Кнопками это не ставится, нужно вручную: apt full-upgrade':
        'The buttons do not install this; run manually: apt full-upgrade',
    '⏸ Ubuntu пока отложила: {names}':
        '⏸ Phased by Ubuntu for now: {names}',
    '⚠️ Осталось поставить вручную: {n}':
        '⚠️ Left to install manually: {n}',
    '🛡 Безопасность ({n})':
        '🛡 Security ({n})',
    '⬆️ Все ({n})':
        '⬆️ All ({n})',
    '🛡 — обновления безопасности. Установка — после подтверждения; сервер сам не перезагружается.':
        '🛡 marks security updates. Installation starts after confirmation; the server does not reboot on its own.',
    '📦 <b>Установить {what} на всех серверах?</b>':
        '📦 <b>Install {what} on all servers?</b>',
    '⏭ {name}: пропущу, {why}':
        '⏭ {name}: skipping, {why}',
    'Установка пойдёт одновременно, обычно 1–5 минут; итог по каждому серверу придёт отдельным сообщением. Службы на обновлённых библиотеках (Docker с контейнерами, сам бот) могут перезапуститься. Серверы сами не перезагружаются.':
        'Installation runs on all of them at once, usually 1–5 minutes; the result for each server comes as a separate message. Services using updated libraries (Docker with containers, the bot itself) may restart. Servers do not reboot on their own.',
    '✅ {name}: установка запущена':
        '✅ {name}: installation started',
    'Итог по каждому серверу придёт отдельным сообщением.':
        'The result for each server will come as a separate message.',
    '✅ Установка ({what}) завершена':
        '✅ Installation ({what}) finished',
    'ни один пакет не обновился, подробности на сервере: {path}':
        'no package was updated, see on the server: {path}',
    '⚠️ Не дождался итога установки обновлений ({what}): проверьте сервер':
        '⚠️ No result of the update installation ({what}): check the server',
    'установка обновлений на всех серверах: {what} ({names})':
        'installing updates on all servers: {what} ({names})',
}
