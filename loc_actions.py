"""Переводы: Действия, обновления пакетов и бота, бэкапы (actions, pkgupdates, updater, backups).

Ключ — русская строка из кода, значение — перевод. Собираются в locales.py."""

UK = {
    "с этого IP сейчас открыта SSH-сессия, не блокирую":
        "з цієї IP зараз відкрита SSH-сесія, не блокую",
    "это локальный или служебный адрес":
        "це локальна або службова адреса",
    "фаервол ufw выключен":
        "фаєрвол ufw вимкнено",
    "этот IP блокировал не бот":
        "цю IP блокував не бот",
    "это процесс обновления бота, его нельзя останавливать":
        "це процес оновлення бота, його не можна зупиняти",
    "нет прав: на сервере не настроено правило sudo для бота (см. README)":
        "немає прав: на сервері не налаштовано правило sudo для бота (див. README)",
    "неверное имя контейнера":
        "неправильне ім'я контейнера",
    "процесс уже завершился (PID занят другим процессом)":
        "процес уже завершився (PID зайнятий іншим процесом)",
    "процесс уже завершился":
        "процес уже завершився",
    "перезапуск контейнера {arg}":
        "перезапуск контейнера {arg}",
    "перезапуск службы {arg}":
        "перезапуск служби {arg}",
    "остановка процесса {name} (PID {arg})":
        "зупинка процесу {name} (PID {arg})",
    "перезагрузка сервера":
        "перезавантаження сервера",
    "обновление бота до {arg}":
        "оновлення бота до {arg}",
    "удаление старых копий кода":
        "видалення старих копій коду",
    "блокировка IP {arg}":
        "блокування IP {arg}",
    "разблокировка IP {arg}":
        "розблокування IP {arg}",
    "бот":
        "бот",
    "файл больше 45 МБ, Telegram его не примет":
        "файл більший за 45 МБ, Telegram його не прийме",
    "в папке нет копий":
        "у папці немає копій",
    "помощник не ответил":
        "помічник не відповів",
    "💻 На ПК: копии ещё ни разу не забирались (см. README, «Копии на ПК»)":
        "💻 На ПК: копії ще жодного разу не забиралися (див. README, «Копії на ПК»)",
    "{v} На ПК: забраны {fmt_duration} назад, {len} файл(а), {fmt}":
        "{v} На ПК: забрано {fmt_duration} тому, {len} файл(и), {fmt}",
    "в копии нет config.yaml":
        "у копії немає config.yaml",
    "config.yaml в копии без токена":
        "config.yaml у копії без токена",
    "metrics.db повреждена: {check}":
        "metrics.db пошкоджена: {check}",
    "история: {rows} записей":
        "історія: {rows} записів",
    "🧪 <b>Проверка резервных копий</b>":
        "🧪 <b>Перевірка резервних копій</b>",
    "✅ {title}: {escape} читается целиком ({members} файл(ов), {fmt}{extra})":
        "✅ {title}: {escape} читається повністю ({members} файл(ів), {fmt}{extra})",
    "⚠️ Чужие копии не проверены: {escape}":
        "⚠️ Інші копії не перевірено: {escape}",
    "💻 ПК не забирал резервные копии уже {age:.0f} ч (норма до {limit:.0f} ч). Включён ли компьютер и работает ли задача «monitor-bot-pull»?":
        "💻 ПК не забирав резервні копії вже {age:.0f} год (норма до {limit:.0f} год). Чи ввімкнено комп'ютер і чи працює завдання «monitor-bot-pull»?",
    "💾 Папки с бэкапами {path} нет":
        "💾 Папки з бекапами {path} немає",
    "💾 В {path} нет ни одной резервной копии":
        "💾 У {path} немає жодної резервної копії",
    "💾 Последней резервной копии в {path} уже {age:.0f} ч (норма до {limit:.0f} ч)":
        "💾 Останній резервній копії в {path} вже {age:.0f} год (норма до {limit:.0f} год)",
    "⚠️ Новая копия в {path} намного меньше прошлой: {fmt} против {fmt2}. Проверьте, всё ли в неё попало.":
        "⚠️ Нова копія в {path} значно менша за попередню: {fmt} проти {fmt2}. Перевірте, чи все до неї потрапило.",
    "💾 <b>Резервные копии</b>":
        "💾 <b>Резервні копії</b>",
    "❌ {title}: папки нет":
        "❌ {title}: папки немає",
    "❌ {title}: копий нет":
        "❌ {title}: копій немає",
    "▫️ {title}: копий пока нет":
        "▫️ {title}: копій поки немає",
    "{v} {title}: последняя {fmt_duration} назад, {fmt}, всего {count} шт. ({fmt2})":
        "{v} {title}: остання {fmt_duration} тому, {fmt}, усього {count} шт. ({fmt2})",
    "Бот (настройки, состояние, история)":
        "Бот (налаштування, стан, історія)",
    "\n   Каждый день в {t}, храню {v} шт.":
        "\n   Щодня о {t}, зберігаю {v} шт.",
    "\n   По расписанию: выкл":
        "\n   За розкладом: вимк.",
    "Чужие бэкапы: помощник не настроен (см. README, раздел «Резервные копии»)":
        "Інші бекапи: помічник не налаштовано (див. README, розділ «Резервні копії»)",
    "📤 Каждый день присылаю копии сюда, в Telegram":
        "📤 Щодня надсилаю копії сюди, у Telegram",
    "неизвестна":
        "невідома",
    "✅ Бот обновлён до {sha} (было {short}).{notes}":
        "✅ Бота оновлено до {sha} (було {short}).{notes}",
    "↩️ Обновление до {sha} не удалось: {error}. Работает прежняя версия.{notes}":
        "↩️ Оновлення до {sha} не вдалося: {error}. Працює попередня версія.{notes}",
    "\nТесты: {tests}":
        "\nТести: {tests}",
    "❌ Обновление до {sha} не удалось: {v}.{tests}{notes}":
        "❌ Оновлення до {sha} не вдалося: {v}.{tests}{notes}",
    "сегодня":
        "сьогодні",
    "{days} дн. назад":
        "{days} дн. тому",
    'это установка обновлений пакетов, её нельзя прерывать':
        'це встановлення оновлень пакетів, його не можна переривати',
    'идёт установка обновлений, списки обновлю после неё':
        'триває встановлення оновлень, списки оновлю після нього',
    'установка обновлений пакетов: {what}':
        'встановлення оновлень пакетів: {what}',
    '\n🛡 — обновление безопасности. Установка идёт только после подтверждения; настройки пакетов не меняются, пакеты не удаляются. Сервер сам не перезагружается.':
        '\n🛡 — оновлення безпеки. Встановлення йде лише після підтвердження; налаштування пакетів не змінюються, пакети не видаляються. Сервер сам не перезавантажується.',
    '📦 <b>Обновления пакетов</b>':
        '📦 <b>Оновлення пакетів</b>',
    'Списки пакетов обновлены: {local_dt}':
        'Списки пакетів оновлено: {local_dt}',
    'Доступно обновлений: {len}, из них безопасности: {sec}':
        'Доступно оновлень: {len}, з них безпеки: {sec}',
    'все обновления':
        'усі оновлення',
    'Не удалось получить список: apt недоступен или не ответил':
        'Не вдалося отримати список: apt недоступний або не відповів',
    '✅ Все пакеты обновлены':
        '✅ Усі пакети оновлені',
    '❌ Установка ({what}) не удалась: {error}':
        '❌ Встановлення ({what}) не вдалося: {error}',
    'Остались без обновления: {len} ({names})':
        'Залишились без оновлення: {len} ({names})',
    'Перезапущены службы: {names}':
        'Перезапущено служби: {names}',
    'Последние строки:\n{tail}':
        'Останні рядки:\n{tail}',
    '✅ Установлены {what}: {len} пак. ({names})':
        '✅ Встановлено {what}: {len} пак. ({names})',
    '✅ Установка ({what}) завершена, новых версий не было':
        '✅ Встановлення ({what}) завершено, нових версій не було',
    'Успели обновиться: {len} пак. ({names})':
        'Встигли оновитися: {len} пак. ({names})',
    '♻️ Нужна перезагрузка сервера':
        '♻️ Потрібне перезавантаження сервера',
    '⏸ — Ubuntu выпускает это обновление поэтапно, до этого сервера очередь ещё не дошла. Когда дойдёт (обычно за несколько дней), его поставит «Установить все».':
        '⏸ — Ubuntu випускає це оновлення поетапно, до цього сервера черга ще не дійшла. Коли дійде (зазвичай за кілька днів), його встановить «Встановити всі».',
    '⏸ — apt держит обновление: для него пришлось бы удалить другие пакеты, или помощник (агент) на сервере старый и не умеет ставить ядра. Ставится вручную: apt full-upgrade.':
        '⏸ — apt утримує оновлення: для нього довелося б видалити інші пакети, або помічник (агент) на сервері старий і не вміє ставити ядра. Встановлюється вручну: apt full-upgrade.',
    '⏸ Отложены Ubuntu (поэтапный выпуск, придут позже): {len} ({names})':
        '⏸ Відкладені Ubuntu (поетапний випуск, прийдуть пізніше): {len} ({names})',
    "обновление образа контейнера {arg}":
        "оновлення образу контейнера {arg}",
    "⬆️ Обновить":
        "⬆️ Оновити",
}

EN = {
    "с этого IP сейчас открыта SSH-сессия, не блокирую":
        "this IP has an open SSH session right now, not blocking",
    "это локальный или служебный адрес":
        "this is a local or special address",
    "фаервол ufw выключен":
        "the ufw firewall is disabled",
    "этот IP блокировал не бот":
        "this IP was not blocked by the bot",
    "это процесс обновления бота, его нельзя останавливать":
        "this is the bot update process, it can't be stopped",
    "нет прав: на сервере не настроено правило sudo для бота (см. README)":
        "no permission: the sudo rule for the bot is not set up on the server (see README)",
    "неверное имя контейнера":
        "invalid container name",
    "процесс уже завершился (PID занят другим процессом)":
        "the process has already exited (the PID is taken by another process)",
    "процесс уже завершился":
        "the process has already exited",
    "перезапуск контейнера {arg}":
        "restart of container {arg}",
    "перезапуск службы {arg}":
        "restart of service {arg}",
    "остановка процесса {name} (PID {arg})":
        "stopping process {name} (PID {arg})",
    "перезагрузка сервера":
        "server reboot",
    "обновление бота до {arg}":
        "bot update to {arg}",
    "удаление старых копий кода":
        "removing old code copies",
    "блокировка IP {arg}":
        "blocking IP {arg}",
    "разблокировка IP {arg}":
        "unblocking IP {arg}",
    "бот":
        "bot",
    "файл больше 45 МБ, Telegram его не примет":
        "the file is larger than 45 MB, Telegram won't accept it",
    "в папке нет копий":
        "there are no backups in the folder",
    "помощник не ответил":
        "the helper did not respond",
    "💻 На ПК: копии ещё ни разу не забирались (см. README, «Копии на ПК»)":
        "💻 PC: backups have never been pulled yet (see README, \"Copies on the PC\")",
    "{v} На ПК: забраны {fmt_duration} назад, {len} файл(а), {fmt}":
        "{v} PC: pulled {fmt_duration} ago, {len} file(s), {fmt}",
    "в копии нет config.yaml":
        "config.yaml is missing from the backup",
    "config.yaml в копии без токена":
        "config.yaml in the backup has no token",
    "metrics.db повреждена: {check}":
        "metrics.db is corrupted: {check}",
    "история: {rows} записей":
        "history: {rows} records",
    "🧪 <b>Проверка резервных копий</b>":
        "🧪 <b>Backup check</b>",
    "✅ {title}: {escape} читается целиком ({members} файл(ов), {fmt}{extra})":
        "✅ {title}: {escape} reads in full ({members} file(s), {fmt}{extra})",
    "⚠️ Чужие копии не проверены: {escape}":
        "⚠️ Other backups were not checked: {escape}",
    "💻 ПК не забирал резервные копии уже {age:.0f} ч (норма до {limit:.0f} ч). Включён ли компьютер и работает ли задача «monitor-bot-pull»?":
        "💻 The PC hasn't pulled backups for {age:.0f} h (limit {limit:.0f} h). Is the computer on and is the \"monitor-bot-pull\" task running?",
    "💾 Папки с бэкапами {path} нет":
        "💾 Backup folder {path} does not exist",
    "💾 В {path} нет ни одной резервной копии":
        "💾 There are no backups in {path}",
    "💾 Последней резервной копии в {path} уже {age:.0f} ч (норма до {limit:.0f} ч)":
        "💾 The latest backup in {path} is {age:.0f} h old (limit {limit:.0f} h)",
    "⚠️ Новая копия в {path} намного меньше прошлой: {fmt} против {fmt2}. Проверьте, всё ли в неё попало.":
        "⚠️ The new backup in {path} is much smaller than the previous one: {fmt} vs {fmt2}. Check that everything got into it.",
    "💾 <b>Резервные копии</b>":
        "💾 <b>Backups</b>",
    "❌ {title}: папки нет":
        "❌ {title}: folder does not exist",
    "❌ {title}: копий нет":
        "❌ {title}: no backups",
    "▫️ {title}: копий пока нет":
        "▫️ {title}: no backups yet",
    "{v} {title}: последняя {fmt_duration} назад, {fmt}, всего {count} шт. ({fmt2})":
        "{v} {title}: latest {fmt_duration} ago, {fmt}, {count} in total ({fmt2})",
    "Бот (настройки, состояние, история)":
        "Bot (settings, state, history)",
    "\n   Каждый день в {t}, храню {v} шт.":
        "\n   Every day at {t}, keeping {v}",
    "\n   По расписанию: выкл":
        "\n   On schedule: off",
    "Чужие бэкапы: помощник не настроен (см. README, раздел «Резервные копии»)":
        "Other backups: the helper is not set up (see README, \"Backups\" section)",
    "📤 Каждый день присылаю копии сюда, в Telegram":
        "📤 Sending backups here to Telegram every day",
    "неизвестна":
        "unknown",
    "✅ Бот обновлён до {sha} (было {short}).{notes}":
        "✅ The bot was updated to {sha} (was {short}).{notes}",
    "↩️ Обновление до {sha} не удалось: {error}. Работает прежняя версия.{notes}":
        "↩️ Update to {sha} failed: {error}. The previous version is running.{notes}",
    "\nТесты: {tests}":
        "\nTests: {tests}",
    "❌ Обновление до {sha} не удалось: {v}.{tests}{notes}":
        "❌ Update to {sha} failed: {v}.{tests}{notes}",
    "сегодня":
        "today",
    "{days} дн. назад":
        "{days} days ago",
    'это установка обновлений пакетов, её нельзя прерывать':
        'this is a package upgrade, it must not be interrupted',
    'идёт установка обновлений, списки обновлю после неё':
        'a package upgrade is running, I will refresh the lists after it',
    'установка обновлений пакетов: {what}':
        'package upgrade: {what}',
    '\n🛡 — обновление безопасности. Установка идёт только после подтверждения; настройки пакетов не меняются, пакеты не удаляются. Сервер сам не перезагружается.':
        '\n🛡 — security update. Upgrades start only after confirmation; package configs are kept, no packages are removed. The server does not reboot by itself.',
    '📦 <b>Обновления пакетов</b>':
        '📦 <b>Package updates</b>',
    'Списки пакетов обновлены: {local_dt}':
        'Package lists refreshed: {local_dt}',
    'Доступно обновлений: {len}, из них безопасности: {sec}':
        'Updates available: {len}, security: {sec}',
    'все обновления':
        'all updates',
    'Не удалось получить список: apt недоступен или не ответил':
        'Could not get the list: apt is unavailable or did not respond',
    '✅ Все пакеты обновлены':
        '✅ All packages are up to date',
    '❌ Установка ({what}) не удалась: {error}':
        '❌ Upgrade ({what}) failed: {error}',
    'Остались без обновления: {len} ({names})':
        'Not upgraded: {len} ({names})',
    'Перезапущены службы: {names}':
        'Services restarted: {names}',
    'Последние строки:\n{tail}':
        'Last lines:\n{tail}',
    '✅ Установлены {what}: {len} пак. ({names})':
        '✅ Installed {what}: {len} pkg. ({names})',
    '✅ Установка ({what}) завершена, новых версий не было':
        '✅ Upgrade ({what}) finished, there were no new versions',
    'Успели обновиться: {len} пак. ({names})':
        'Upgraded before the failure: {len} pkg. ({names})',
    '♻️ Нужна перезагрузка сервера':
        '♻️ Server reboot required',
    '⏸ — Ubuntu выпускает это обновление поэтапно, до этого сервера очередь ещё не дошла. Когда дойдёт (обычно за несколько дней), его поставит «Установить все».':
        '⏸ — Ubuntu is rolling this update out in phases and has not reached this server yet. Once it does (usually within a few days), «Install all» will install it.',
    '⏸ — apt держит обновление: для него пришлось бы удалить другие пакеты, или помощник (агент) на сервере старый и не умеет ставить ядра. Ставится вручную: apt full-upgrade.':
        '⏸ — apt is holding this update back: it would require removing other packages, or the helper (agent) on the server is old and cannot install kernels. Install manually: apt full-upgrade.',
    '⏸ Отложены Ubuntu (поэтапный выпуск, придут позже): {len} ({names})':
        '⏸ Deferred by Ubuntu (phased rollout, will come later): {len} ({names})',
    "обновление образа контейнера {arg}":
        "container image update {arg}",
    "⬆️ Обновить":
        "⬆️ Update",
}
