"""Переводы: Клавиатуры, карточки, команды и кнопки (views, buttons, commands, bot, tgcore, jobs, settings).

Ключ — русская строка из кода, значение — перевод. Собираются в locales.py."""

UK = {
    "неизвестное действие":
        "невідома дія",
    "📊 Статус":
        "📊 Статус",
    "🔝 Процессы":
        "🔝 Процеси",
    "⚙️ Службы":
        "⚙️ Служби",
    "🚨 Алерты":
        "🚨 Алерти",
    "🛠 Настройки":
        "🛠 Налаштування",
    "🔄 Обновить":
        "🔄 Оновити",
    "📈 График":
        "📈 Графік",
    "🌐 Сеть и диск":
        "🌐 Мережа і диск",
    "По RAM":
        "За RAM",
    "По CPU":
        "За CPU",
    "Показать 20":
        "Показати 20",
    "Показать 10":
        "Показати 10",
    "⛔ Остановить…":
        "⛔ Зупинити…",
    "✏️ Что отслеживать":
        "✏️ Що відстежувати",
    "🧰 Действия":
        "🧰 Дії",
    "📜 Логи":
        "📜 Логи",
    "♻️ Перезапустить":
        "♻️ Перезапустити",
    "🚫 Заблокировать {key}":
        "🚫 Заблокувати {key}",
    "✔️ Принял":
        "✔️ Прийняв",
    "💤 Этот на 1 ч":
        "💤 Цей на 1 год",
    "🔕 Все на 1 ч":
        "🔕 Усі на 1 год",
    "🌙 До утра":
        "🌙 До ранку",
    "📊 Статус сейчас":
        "📊 Статус зараз",
    "Сразу {len} событий:":
        "Одразу {len} подій:",
    "✔️ Принять все":
        "✔️ Прийняти всі",
    "🚨 Активные алерты":
        "🚨 Активні алерти",
    "⛔ Остановить процесс":
        "⛔ Зупинити процес",
    "📜 Журнал действий":
        "📜 Журнал дій",
    "🔄 Перезагрузить сервер":
        "🔄 Перезавантажити сервер",
    "🧰 <b>Действия</b>\nКаждое действие нужно подтвердить. Контейнеры перезапускаются через помощник, службы — только из списка action_services в config.yaml.":
        "🧰 <b>Дії</b>\nКожну дію потрібно підтвердити. Контейнери перезапускаються через помічник, служби — лише зі списку action_services у config.yaml.",
    "✅ Да, выполнить":
        "✅ Так, виконати",
    "✖️ Отмена":
        "✖️ Скасувати",
    "📜 Журнал действий пуст":
        "📜 Журнал дій порожній",
    "📜 <b>Последние действия</b>":
        "📜 <b>Останні дії</b>",
    "📈 Данных для графика пока нет: история копится раз в минуту, загляните чуть позже.":
        "📈 Даних для графіка поки немає: історія збирається раз на хвилину, загляньте трохи згодом.",
    "100 строк":
        "100 рядків",
    "30 строк":
        "30 рядків",
    "📒 Журнал":
        "📒 Журнал",
    "🔔 Включить уведомления":
        "🔔 Увімкнути сповіщення",
    "🔕 1 ч":
        "🔕 1 год",
    "🔕 3 ч":
        "🔕 3 год",
    "✅ Закончить обслуживание":
        "✅ Завершити обслуговування",
    "🔧 Обслуживание:":
        "🔧 Обслуговування:",
    "30 мин":
        "30 хв",
    "1 ч":
        "1 год",
    "2 ч":
        "2 год",
    "🔕 Уведомления выключены до {fmt_local}":
        "🔕 Сповіщення вимкнено до {fmt_local}",
    "🔧 Идёт обслуживание до {fmt_local}: алерты не приходят, проблемы пишутся в журнал как плановые":
        "🔧 Триває обслуговування до {fmt_local}: алерти не надходять, проблеми записуються в журнал як планові",
    "🌙 Сейчас тихие часы: приходят только критичные алерты":
        "🌙 Зараз тихі години: надходять лише критичні алерти",
    "🚨 <b>Активные алерты</b>":
        "🚨 <b>Активні алерти</b>",
    " ({int} мин)":
        " ({int} хв)",
    " ✔️ принято":
        " ✔️ прийнято",
    " 💤 до {fmt_local}":
        " 💤 до {fmt_local}",
    "✅ Активных алертов нет":
        "✅ Активних алертів немає",
    "🛠 <b>Настройки</b>":
        "🛠 <b>Налаштування</b>",
    "CPU ≥ {cpu}%, RAM ≥ {ram}%, диск ≥ {disk}%":
        "CPU ≥ {cpu}%, RAM ≥ {ram}%, диск ≥ {disk}%",
    "Сколько должно держаться превышение: {v} мин":
        "Скільки має тривати перевищення: {v} хв",
    "Проверка каждые {check_interval_sec} с":
        "Перевірка кожні {check_interval_sec} с",
    "Тихие часы: {start}–{end}":
        "Тихі години: {start}–{end}",
    "Тихие часы: выкл":
        "Тихі години: вимк.",
    "Напоминать о нерешённой проблеме: каждые {remind} мин":
        "Нагадувати про невирішену проблему: кожні {remind} хв",
    "Напоминания: выкл":
        "Нагадування: вимк.",
    "Ежедневная сводка: в {summary}":
        "Щоденне зведення: о {summary}",
    "Ежедневная сводка: выкл":
        "Щоденне зведення: вимк.",
    "Недельный отчёт: по понедельникам в {weekly_report}":
        "Тижневий звіт: щопонеділка о {weekly_report}",
    "Недельный отчёт: выкл":
        "Тижневий звіт: вимк.",
    "Служб: {len}, контейнеров: {len2}, процессов: {len3}":
        "Служб: {len}, контейнерів: {len2}, процесів: {len3}",
    "все контейнеры":
        "усі контейнери",
    "только из списка":
        "лише зі списку",
    ", ошибки в логах не чаще раза в {v} мин":
        ", помилки в логах не частіше ніж раз на {v} хв",
    ", ошибки в логах: выкл":
        ", помилки в логах: вимк.",
    "Проверок снаружи: {len}":
        "Перевірок ззовні: {len}",
    ", SSL предупреждать за {v} дн.":
        ", SSL попереджати за {v} дн.",
    "Часовой пояс: {tz}":
        "Часовий пояс: {tz}",
    "Версия бота: {short}":
        "Версія бота: {short}",
    "Язык: {name}":
        "Мова: {name}",
    "⬅️ Назад":
        "⬅️ Назад",
    "🚫 Заблокированные IP":
        "🚫 Заблоковані IP",
    "Доступ закрыт. Ваш chat_id: <code>{id}</code>\nДобавьте его в allowed_chats в config.yaml и перезапустите бота.":
        "Доступ закрито. Ваш chat_id: <code>{id}</code>\nДодайте його в allowed_chats у config.yaml і перезапустіть бота.",
    "👋 Бот мониторинга сервера. Управляйте кнопками внизу или командами:\n/status /procs /mem /services /alerts /report /billing /settings /logs /chart /actions /probe /backup\n/mute 2h — выключить уведомления, /unmute — включить\n/lang — язык / мова / language":
        "👋 Бот моніторингу сервера. Керуйте кнопками внизу або командами:\n/status /procs /mem /services /alerts /report /billing /settings /logs /chart /actions /probe /backup\n/mute 2h — вимкнути сповіщення, /unmute — увімкнути\n/lang — мова / язык / language",
    "Чьи логи показать? Или /logs имя_контейнера":
        "Чиї логи показати? Або /logs ім'я_контейнера",
    "Неверное имя контейнера: {escape}":
        "Неправильне ім'я контейнера: {escape}",
    "Действия выключены (actions_enabled: false в config.yaml)":
        "Дії вимкнено (actions_enabled: false у config.yaml)",
    "Не понял цель «{escape}».\n\n{PROBES_HELP}":
        "Не зрозумів ціль «{escape}».\n\n{PROBES_HELP}",
    "Уже проверяю: {escape}":
        "Уже перевіряю: {escape}",
    "Максимум 30 целей. Удалите лишние в /probe":
        "Максимум 30 цілей. Видаліть зайві в /probe",
    "➕ Добавлено: {escape}":
        "➕ Додано: {escape}",
    "📅 Отчёт за неделю":
        "📅 Звіт за тиждень",
    "Формат: /mute 30m, /mute 2h, /mute 1d (до 30 дней)":
        "Формат: /mute 30m, /mute 2h, /mute 1d (до 30 днів)",
    "✅ Обслуживание закончено, алерты снова приходят":
        "✅ Обслуговування завершено, алерти знову надходять",
    "🔧 Обслуживание до {fmt_local}: алерты не приходят":
        "🔧 Обслуговування до {fmt_local}: алерти не надходять",
    "✅ Обслуживание закончилось, алерты снова приходят.":
        "✅ Обслуговування закінчилося, алерти знову надходять.",
    "Сейчас есть проблемы, алерты по ним придут в ближайшие минуты: ":
        "Зараз є проблеми, алерти щодо них надійдуть найближчими хвилинами: ",
    "Проблем сейчас нет.":
        "Проблем зараз немає.",
    "Формат: /maint 30m, /maint 2h (до суток), /maint off":
        "Формат: /maint 30m, /maint 2h (до доби), /maint off",
    "🔔 Уведомления включены":
        "🔔 Сповіщення увімкнено",
    "Доступ закрыт":
        "Доступ закрито",
    "Эта проблема уже решена":
        "Цю проблему вже вирішено",
    "Принято: напоминаний не будет, пока проблема не исчезнет":
        "Прийнято: нагадувань не буде, доки проблема не зникне",
    "Принято: {len}":
        "Прийнято: {len}",
    "Активных алертов нет":
        "Активних алертів немає",
    "Об этой проблеме молчу до {fmt_local}":
        "Про цю проблему мовчу до {fmt_local}",
    "Настройки сброшены к config.yaml":
        "Налаштування скинуто до config.yaml",
    "Отслеживаю: ":
        "Відстежую: ",
    "Не отслеживаю: ":
        "Не відстежую: ",
    "Данных за этот период пока нет":
        "Даних за цей період поки немає",
    "Следующий вход с любого IP придёт как новый":
        "Наступний вхід із будь-якої IP надійде як новий",
    "Удалено: ":
        "Видалено: ",
    "Уже удалено":
        "Уже видалено",
    "Проверено":
        "Перевірено",
    "Сохранено":
        "Збережено",
    "Делаю копию…":
        "Роблю копію…",
    "💾 Готово: {escape}, {fmt_bytes}":
        "💾 Готово: {escape}, {fmt_bytes}",
    ", удалено старых: {removed}":
        ", видалено старих: {removed}",
    "Отправляю…":
        "Надсилаю…",
    "Копий бота ещё нет. Нажмите «Сделать копию бота сейчас».":
        "Копій бота ще немає. Натисніть «Зробити копію бота зараз».",
    "Не удалось: {escape}":
        "Не вдалося: {escape}",
    "💾 {name} с {HOST}":
        "💾 {name} з {HOST}",
    "Проверяю копии, это может занять пару минут…":
        "Перевіряю копії, це може зайняти кілька хвилин…",
    "Обновлено":
        "Оновлено",
    "Не удалось проверить":
        "Не вдалося перевірити",
    "Действия выключены в config.yaml":
        "Дії вимкнено в config.yaml",
    "Неверная версия":
        "Неправильна версія",
    "⬆️ Обновить бота до <b>{sha}</b>?{changes}\n\nСначала тесты, потом перезапуск бота (около минуты без ответа). Если что-то пойдёт не так, вернётся прежняя версия.":
        "⬆️ Оновити бота до <b>{sha}</b>?{changes}\n\nСпочатку тести, потім перезапуск бота (близько хвилини без відповіді). Якщо щось піде не так, повернеться попередня версія.",
    "Не удалось получить список: {escape}":
        "Не вдалося отримати список: {escape}",
    "Старых копий: {len}, удалять нечего":
        "Старих копій: {len}, видаляти нічого",
    "🧽 Удалить {len} старых копий кода и освободить {fmt_bytes}? Две самые новые останутся.\n{names}":
        "🧽 Видалити {len} старих копій коду та звільнити {fmt_bytes}? Дві найновіші залишаться.\n{names}",
    "Собираю отчёт…":
        "Збираю звіт…",
    "Ошибка, подробности в журнале бота":
        "Помилка, подробиці в журналі бота",
    "⛔ <b>Какой процесс остановить?</b> (SIGTERM, процесс может завершиться не сразу)":
        "⛔ <b>Який процес зупинити?</b> (SIGTERM, процес може завершитися не одразу)",
    "♻️ Перезапустить контейнер <b>{escape}</b>?\nБот внутри будет недоступен несколько секунд.":
        "♻️ Перезапустити контейнер <b>{escape}</b>?\nБот усередині буде недоступний кілька секунд.",
    "Служба {escape} не входит в action_services в config.yaml":
        "Служба {escape} не входить до action_services у config.yaml",
    "♻️ Перезапустить службу <b>{escape}</b>?":
        "♻️ Перезапустити службу <b>{escape}</b>?",
    "Процесс уже завершился":
        "Процес уже завершився",
    "⛔ Остановить процесс <b>{escape}</b> (PID {pid})?\n<code>{escape2}</code>":
        "⛔ Зупинити процес <b>{escape}</b> (PID {pid})?\n<code>{escape2}</code>",
    "Снять блокировку с <b>{escape}</b>?":
        "Зняти блокування з <b>{escape}</b>?",
    "🚫 Бот пока никого не блокировал.\nЗаблокировать вручную: <code>/ban IP</code>":
        "🚫 Бот поки нікого не блокував.\nЗаблокувати вручну: <code>/ban IP</code>",
    " (автобан навсегда)":
        " (автобан назавжди)",
    " (автобан до {local_dt})":
        " (автобан до {local_dt})",
    "✅ Разблокировать {ip}":
        "✅ Розблокувати {ip}",
    "🚫 <b>Заблокированные ботом IP ({len})</b>\n":
        "🚫 <b>Заблоковані ботом IP ({len})</b>\n",
    "🔄 <b>Перезагрузить сервер?</b>\nСервер и все контейнеры будут недоступны 1–2 минуты.":
        "🔄 <b>Перезавантажити сервер?</b>\nСервер і всі контейнери будуть недоступні 1–2 хвилини.",
    "Да, перезагрузить":
        "Так, перезавантажити",
    "Это не IP-адрес: {escape}":
        "Це не IP-адреса: {escape}",
    "Локальные адреса не блокирую":
        "Локальні адреси не блокую",
    "\n⚠️ С этого IP раньше был успешный вход по SSH. Если это вы, не блокируйте.":
        "\n⚠️ З цієї IP раніше був успішний вхід по SSH. Якщо це ви, не блокуйте.",
    "🚫 Заблокировать все входящие соединения с <b>{escape}</b> (ufw)?{note}\nIP с открытой сейчас SSH-сессией помощник не заблокирует, чтобы не отрезать вас.":
        "🚫 Заблокувати всі вхідні з'єднання з <b>{escape}</b> (ufw)?{note}\nIP з відкритою зараз SSH-сесією помічник не заблокує, щоб не відрізати вас.",
    "Формат: /ban 203.0.113.5. Список заблокированных — «Настройки → 🛡 Безопасность».":
        "Формат: /ban 203.0.113.5. Список заблокованих — «Налаштування → 🛡 Безпека».",
    "⌛ Подтверждение устарело, начните заново":
        "⌛ Підтвердження застаріло, почніть заново",
    "✖️ Отменено: {describe}":
        "✖️ Скасовано: {describe}",
    "Отменено":
        "Скасовано",
    "⚠️ <b>Точно перезагрузить сервер?</b> Это второе и последнее подтверждение.":
        "⚠️ <b>Точно перезавантажити сервер?</b> Це друге й останнє підтвердження.",
    "🔄 Перезагрузить сейчас":
        "🔄 Перезавантажити зараз",
    "⏳ Выполняю: {describe}…":
        "⏳ Виконую: {describe}…",
    "{icon} {describe}: итог — следующим сообщением.":
        "{icon} {describe}: підсумок — наступним повідомленням.",
    "⏳ Обновление до {arg} запущено. Сначала тесты новой версии, потом перезапуск. Результат пришлю через 1–3 минуты.":
        "⏳ Оновлення до {arg} запущено. Спочатку тести нової версії, потім перезапуск. Результат надішлю за 1–3 хвилини.",
    "готово":
        "готово",
    "ошибка без вывода":
        "помилка без виводу",
    "автобан истёк: ":
        "автобан минув: ",
    "автобан ({why}): {out}":
        "автобан ({why}): {out}",
    "{n} попыток":
        "{n} спроб",
    "подборщики из одной подсети: ":
        "підбирачі з однієї підмережі: ",
    "навсегда":
        "назавжди",
    " (уже банили)":
        " (уже банили)",
    "подсеть {target} {dur} ({n} IP подбирали пароль)":
        "підмережа {target} {dur} ({n} IP підбирали пароль)",
    "{target} {dur} ({n} попыток за час)":
        "{target} {dur} ({n} спроб за годину)",
    "🚫 Автобан: ":
        "🚫 Автобан: ",
    "<b>{escape}</b>\n❌ Не удалось сделать копию бота: {escape2}":
        "<b>{escape}</b>\n❌ Не вдалося зробити копію бота: {escape2}",
    "❌ Не все копии удалось отправить:\n":
        "❌ Не всі копії вдалося надіслати:\n",
    "<b>{escape}</b>\n❌ Не удалось проверить копии: {escape2}":
        "<b>{escape}</b>\n❌ Не вдалося перевірити копії: {escape2}",
    "💾 Бэкапы:":
        "💾 Бекапи:",
    "🚫 Заблокировано IP ботом: {n}":
        "🚫 Заблоковано IP ботом: {n}",
    "📈 За 7 дней":
        "📈 За 7 днів",
    "▶️ Мониторинг запущен на {escape}":
        "▶️ Моніторинг запущено на {escape}",
    "⚠️ {load_error}. Состояние начато заново: алерты, известные IP и сроки автобанов сброшены. Заблокированные IP видны в «Безопасность → Заблокированные IP».":
        "⚠️ {load_error}. Стан розпочато заново: алерти, відомі IP і строки автобанів скинуто. Заблоковані IP видно в «Безпека → Заблоковані IP».",
    "Укажите token в {config_path}":
        "Вкажіть token у {config_path}",
    "Имя сервера: {name}":
        "Ім'я сервера: {name}",
    "Имя как в config.yaml: {name}":
        "Ім'я як у config.yaml: {name}",
    'установка обновлений уже идёт':
        'встановлення оновлень уже триває',
    '📦 Обновления пакетов':
        '📦 Оновлення пакетів',
    '⏳ Установка обновлений запущена ({what}). Результат пришлю, когда закончится, обычно через 1–5 минут.':
        '⏳ Встановлення оновлень запущено ({what}). Результат надішлю, коли завершиться, зазвичай за 1–5 хвилин.',
    'Нечего устанавливать':
        'Нічого встановлювати',
    'Не удалось обновить списки пакетов: {escape}':
        'Не вдалося оновити списки пакетів: {escape}',
    '📦 Установить {what}: {len} пак.?\n<code>{names}</code>\n\nУстановка идёт в фоне, обычно 1–5 минут. Службы, которые используют обновлённые библиотеки, перезапустятся автоматически (это может быть Docker с контейнерами и сам бот), поэтому бот может ненадолго замолчать. Настройки пакетов не меняются, пакеты не удаляются. Сервер сам не перезагружается: если перезагрузка нужна, бот напишет.':
        '📦 Встановити {what}: {len} пак.?\n<code>{names}</code>\n\nВстановлення йде у фоні, зазвичай 1–5 хвилин. Служби, які використовують оновлені бібліотеки, перезапустяться автоматично (це може бути Docker з контейнерами і сам бот), тому бот може ненадовго замовкнути. Налаштування пакетів не змінюються, пакети не видаляються. Сервер сам не перезавантажується: якщо потрібне перезавантаження, бот напише.',
    '📦 Показать и установить':
        '📦 Показати й встановити',
    '✅ Да, установить':
        '✅ Так, встановити',
    'Обновляю списки пакетов, это может занять минуту…':
        'Оновлюю списки пакетів, це може зайняти хвилину…',
    '📦 Обновления':
        '📦 Оновлення',
    "Сервера {name} нет в remote_servers":
        "Сервера {name} немає в remote_servers",
    "⏳ Установка обновлений на {name} запущена ({what}). Проверить: «📦 Обновления» в карточке сервера.":
        "⏳ Встановлення оновлень на {name} запущено ({what}). Перевірити: «📦 Оновлення» в картці сервера.",
    "📋 Отчёт":
        "📋 Звіт",
    "📋 Отчёт о серверах":
        "📋 Звіт про сервери",
    "Отчёт о серверах за сутки: каждый день в {t}":
        "Звіт про сервери за добу: щодня о {t}",
    "Отчёт о серверах за сутки: выкл":
        "Звіт про сервери за добу: вимк",
    '💰 Оплата':
        '💰 Оплата',
    '📣 Хостинги':
        '📣 Хостинги',
    '📦 Тарифы':
        '📦 Тарифи',
    "Подтвердите кнопкой «🔄 Перезагрузить сейчас»":
        "Підтвердіть кнопкою «🔄 Перезавантажити зараз»",
    "⚠️ settings.json был повреждён ({err}), сохранён как settings.json.bad. Настройки восстановлены из settings.json.bak, последнее изменение из Telegram могло потеряться.":
        "⚠️ settings.json був пошкоджений ({err}), збережений як settings.json.bad. Налаштування відновлено з settings.json.bak, остання зміна з Telegram могла загубитися.",
    "⚠️ settings.json был повреждён ({err}), сохранён как settings.json.bad. Настройки из Telegram сброшены к config.yaml.":
        "⚠️ settings.json був пошкоджений ({err}), збережений як settings.json.bad. Налаштування з Telegram скинуто до config.yaml.",
    "🧰 <b>Действия</b>\nНа каком сервере?":
        "🧰 <b>Дії</b>\nНа якому сервері?",
    "На сервере {name}: <code>/ban 203.0.113.5 {name}</code>":
        "На сервері {name}: <code>/ban 203.0.113.5 {name}</code>",
    '🖥 Сервер {name}: добавьте его имя к команде — /status {name}, /procs {name}, /logs {name}, /actions {name}, /ban IP {name}':
        "🖥 Сервер {name}: додайте його ім'я до команди — /status {name}, /procs {name}, /logs {name}, /actions {name}, /ban IP {name}",
    "🖥 Серверы":
        "🖥 Сервери",
    "⬅️ Все серверы":
        "⬅️ Усі сервери",
    'нет связи':
        "немає зв'язку",
    "⚙️ Службы и логи":
        "⚙️ Служби та логи",
    "диск {n:.0f}%":
        "диск {n:.0f}%",
    "алертов: {n}":
        "алертів: {n}",
    "🖥 <b>Серверы</b>":
        "🖥 <b>Сервери</b>",
    "🌐 сутки ↓ {drx} ↑ {dtx} · месяц ↓ {mrx} ↑ {mtx}":
        "🌐 доба ↓ {drx} ↑ {dtx} · місяць ↓ {mrx} ↑ {mtx}",
    "Проверяю образы, это до минуты…":
        "Перевіряю образи, це до хвилини…",
    "Меряю скорость…":
        "Вимірюю швидкість…",
    "🚀 Тест скорости":
        "🚀 Тест швидкості",
    '⏳ Задержано на {n} мин: не было связи с Telegram':
        "⏳ Затримано на {n} хв: не було зв'язку з Telegram",
    "📜 <b>Журнал действий за неделю</b>":
        "📜 <b>Журнал дій за тиждень</b>",
    "Всего {n}: из Telegram — {m}, сам бот — {a} (из них блокировок IP — {b}). С ошибкой — {e}.":
        "Усього {n}: з Telegram — {m}, сам бот — {a} (з них блокувань IP — {b}). З помилкою — {e}.",
    "За неделю действий не было.":
        "За тиждень дій не було.",
    "Ошибки автоматических действий:":
        "Помилки автоматичних дій:",
    "Последние {n} из Telegram:":
        "Останні {n} з Telegram:",
    '🩹 Автообновления:':
        '🩹 Автооновлення:',
    '🗂 Скрипты копий:':
        '🗂 Скрипти копій:',
    '🧹 Очистка':
        '🧹 Очищення',
}

EN = {
    "неизвестное действие":
        "unknown action",
    "📊 Статус":
        "📊 Status",
    "🔝 Процессы":
        "🔝 Processes",
    "⚙️ Службы":
        "⚙️ Services",
    "🚨 Алерты":
        "🚨 Alerts",
    "🛠 Настройки":
        "🛠 Settings",
    "🔄 Обновить":
        "🔄 Refresh",
    "📈 График":
        "📈 Chart",
    "🌐 Сеть и диск":
        "🌐 Network & disk",
    "По RAM":
        "By RAM",
    "По CPU":
        "By CPU",
    "Показать 20":
        "Show 20",
    "Показать 10":
        "Show 10",
    "⛔ Остановить…":
        "⛔ Stop…",
    "✏️ Что отслеживать":
        "✏️ What to watch",
    "🧰 Действия":
        "🧰 Actions",
    "📜 Логи":
        "📜 Logs",
    "♻️ Перезапустить":
        "♻️ Restart",
    "🚫 Заблокировать {key}":
        "🚫 Block {key}",
    "✔️ Принял":
        "✔️ Got it",
    "💤 Этот на 1 ч":
        "💤 This one for 1 h",
    "🔕 Все на 1 ч":
        "🔕 All for 1 h",
    "🌙 До утра":
        "🌙 Until morning",
    "📊 Статус сейчас":
        "📊 Status now",
    "Сразу {len} событий:":
        "{len} events at once:",
    "✔️ Принять все":
        "✔️ Acknowledge all",
    "🚨 Активные алерты":
        "🚨 Active alerts",
    "⛔ Остановить процесс":
        "⛔ Stop a process",
    "📜 Журнал действий":
        "📜 Action log",
    "🔄 Перезагрузить сервер":
        "🔄 Reboot server",
    "🧰 <b>Действия</b>\nКаждое действие нужно подтвердить. Контейнеры перезапускаются через помощник, службы — только из списка action_services в config.yaml.":
        "🧰 <b>Actions</b>\nEvery action needs confirmation. Containers are restarted via the helper, services only from the action_services list in config.yaml.",
    "✅ Да, выполнить":
        "✅ Yes, do it",
    "✖️ Отмена":
        "✖️ Cancel",
    "📜 Журнал действий пуст":
        "📜 The action log is empty",
    "📜 <b>Последние действия</b>":
        "📜 <b>Recent actions</b>",
    "📈 Данных для графика пока нет: история копится раз в минуту, загляните чуть позже.":
        "📈 No chart data yet: history is recorded once a minute, check back a bit later.",
    "100 строк":
        "100 lines",
    "30 строк":
        "30 lines",
    "📒 Журнал":
        "📒 Log",
    "🔔 Включить уведомления":
        "🔔 Turn on notifications",
    "🔕 1 ч":
        "🔕 1 h",
    "🔕 3 ч":
        "🔕 3 h",
    "✅ Закончить обслуживание":
        "✅ End maintenance",
    "🔧 Обслуживание:":
        "🔧 Maintenance:",
    "30 мин":
        "30 min",
    "1 ч":
        "1 h",
    "2 ч":
        "2 h",
    "🔕 Уведомления выключены до {fmt_local}":
        "🔕 Notifications are off until {fmt_local}",
    "🔧 Идёт обслуживание до {fmt_local}: алерты не приходят, проблемы пишутся в журнал как плановые":
        "🔧 Maintenance until {fmt_local}: no alerts are sent, problems are logged as planned",
    "🌙 Сейчас тихие часы: приходят только критичные алерты":
        "🌙 Quiet hours now: only critical alerts are sent",
    "🚨 <b>Активные алерты</b>":
        "🚨 <b>Active alerts</b>",
    " ({int} мин)":
        " ({int} min)",
    " ✔️ принято":
        " ✔️ acknowledged",
    " 💤 до {fmt_local}":
        " 💤 until {fmt_local}",
    "✅ Активных алертов нет":
        "✅ No active alerts",
    "🛠 <b>Настройки</b>":
        "🛠 <b>Settings</b>",
    "CPU ≥ {cpu}%, RAM ≥ {ram}%, диск ≥ {disk}%":
        "CPU ≥ {cpu}%, RAM ≥ {ram}%, disk ≥ {disk}%",
    "Сколько должно держаться превышение: {v} мин":
        "How long the excess must last: {v} min",
    "Проверка каждые {check_interval_sec} с":
        "Check every {check_interval_sec} s",
    "Тихие часы: {start}–{end}":
        "Quiet hours: {start}–{end}",
    "Тихие часы: выкл":
        "Quiet hours: off",
    "Напоминать о нерешённой проблеме: каждые {remind} мин":
        "Remind about an unresolved problem: every {remind} min",
    "Напоминания: выкл":
        "Reminders: off",
    "Ежедневная сводка: в {summary}":
        "Daily summary: at {summary}",
    "Ежедневная сводка: выкл":
        "Daily summary: off",
    "Недельный отчёт: по понедельникам в {weekly_report}":
        "Weekly report: Mondays at {weekly_report}",
    "Недельный отчёт: выкл":
        "Weekly report: off",
    "Служб: {len}, контейнеров: {len2}, процессов: {len3}":
        "Services: {len}, containers: {len2}, processes: {len3}",
    "все контейнеры":
        "all containers",
    "только из списка":
        "only from the list",
    ", ошибки в логах не чаще раза в {v} мин":
        ", log errors at most once every {v} min",
    ", ошибки в логах: выкл":
        ", log errors: off",
    "Проверок снаружи: {len}":
        "External checks: {len}",
    ", SSL предупреждать за {v} дн.":
        ", SSL warning {v} days ahead",
    "Часовой пояс: {tz}":
        "Time zone: {tz}",
    "Версия бота: {short}":
        "Bot version: {short}",
    "Язык: {name}":
        "Language: {name}",
    "⬅️ Назад":
        "⬅️ Back",
    "🚫 Заблокированные IP":
        "🚫 Blocked IPs",
    "Доступ закрыт. Ваш chat_id: <code>{id}</code>\nДобавьте его в allowed_chats в config.yaml и перезапустите бота.":
        "Access denied. Your chat_id: <code>{id}</code>\nAdd it to allowed_chats in config.yaml and restart the bot.",
    "👋 Бот мониторинга сервера. Управляйте кнопками внизу или командами:\n/status /procs /mem /services /alerts /report /billing /settings /logs /chart /actions /probe /backup\n/mute 2h — выключить уведомления, /unmute — включить\n/lang — язык / мова / language":
        "👋 Server monitoring bot. Use the buttons below or commands:\n/status /procs /mem /services /alerts /report /billing /settings /logs /chart /actions /probe /backup\n/mute 2h to turn notifications off, /unmute to turn them on\n/lang to change the language",
    "Чьи логи показать? Или /logs имя_контейнера":
        "Whose logs should I show? Or /logs container_name",
    "Неверное имя контейнера: {escape}":
        "Invalid container name: {escape}",
    "Действия выключены (actions_enabled: false в config.yaml)":
        "Actions are disabled (actions_enabled: false in config.yaml)",
    "Не понял цель «{escape}».\n\n{PROBES_HELP}":
        "Didn't understand the target \"{escape}\".\n\n{PROBES_HELP}",
    "Уже проверяю: {escape}":
        "Already checking: {escape}",
    "Максимум 30 целей. Удалите лишние в /probe":
        "30 targets at most. Delete extra ones in /probe",
    "➕ Добавлено: {escape}":
        "➕ Added: {escape}",
    "📅 Отчёт за неделю":
        "📅 Weekly report",
    "Формат: /mute 30m, /mute 2h, /mute 1d (до 30 дней)":
        "Format: /mute 30m, /mute 2h, /mute 1d (up to 30 days)",
    "✅ Обслуживание закончено, алерты снова приходят":
        "✅ Maintenance finished, alerts are on again",
    "🔧 Обслуживание до {fmt_local}: алерты не приходят":
        "🔧 Maintenance until {fmt_local}: no alerts are sent",
    "✅ Обслуживание закончилось, алерты снова приходят.":
        "✅ Maintenance is over, alerts are on again.",
    "Сейчас есть проблемы, алерты по ним придут в ближайшие минуты: ":
        "There are problems right now, alerts about them will arrive in the next few minutes: ",
    "Проблем сейчас нет.":
        "No problems right now.",
    "Формат: /maint 30m, /maint 2h (до суток), /maint off":
        "Format: /maint 30m, /maint 2h (up to a day), /maint off",
    "🔔 Уведомления включены":
        "🔔 Notifications are on",
    "Доступ закрыт":
        "Access denied",
    "Эта проблема уже решена":
        "This problem is already resolved",
    "Принято: напоминаний не будет, пока проблема не исчезнет":
        "Acknowledged: no reminders until the problem goes away",
    "Принято: {len}":
        "Acknowledged: {len}",
    "Активных алертов нет":
        "No active alerts",
    "Об этой проблеме молчу до {fmt_local}":
        "Silent about this problem until {fmt_local}",
    "Настройки сброшены к config.yaml":
        "Settings reset to config.yaml",
    "Отслеживаю: ":
        "Watching: ",
    "Не отслеживаю: ":
        "Not watching: ",
    "Данных за этот период пока нет":
        "No data for this period yet",
    "Следующий вход с любого IP придёт как новый":
        "The next login from any IP will be reported as new",
    "Удалено: ":
        "Deleted: ",
    "Уже удалено":
        "Already deleted",
    "Проверено":
        "Checked",
    "Сохранено":
        "Saved",
    "Делаю копию…":
        "Making a backup…",
    "💾 Готово: {escape}, {fmt_bytes}":
        "💾 Done: {escape}, {fmt_bytes}",
    ", удалено старых: {removed}":
        ", old ones deleted: {removed}",
    "Отправляю…":
        "Sending…",
    "Копий бота ещё нет. Нажмите «Сделать копию бота сейчас».":
        "There are no bot backups yet. Tap \"Back up the bot now\".",
    "Не удалось: {escape}":
        "Failed: {escape}",
    "💾 {name} с {HOST}":
        "💾 {name} from {HOST}",
    "Проверяю копии, это может занять пару минут…":
        "Checking backups, this may take a couple of minutes…",
    "Обновлено":
        "Refreshed",
    "Не удалось проверить":
        "Check failed",
    "Действия выключены в config.yaml":
        "Actions are disabled in config.yaml",
    "Неверная версия":
        "Invalid version",
    "⬆️ Обновить бота до <b>{sha}</b>?{changes}\n\nСначала тесты, потом перезапуск бота (около минуты без ответа). Если что-то пойдёт не так, вернётся прежняя версия.":
        "⬆️ Update the bot to <b>{sha}</b>?{changes}\n\nTests first, then the bot restarts (about a minute without replies). If something goes wrong, the previous version comes back.",
    "Не удалось получить список: {escape}":
        "Could not get the list: {escape}",
    "Старых копий: {len}, удалять нечего":
        "Old copies: {len}, nothing to delete",
    "🧽 Удалить {len} старых копий кода и освободить {fmt_bytes}? Две самые новые останутся.\n{names}":
        "🧽 Delete {len} old code copies and free {fmt_bytes}? The two newest stay.\n{names}",
    "Собираю отчёт…":
        "Building the report…",
    "Ошибка, подробности в журнале бота":
        "Error, see the bot log for details",
    "⛔ <b>Какой процесс остановить?</b> (SIGTERM, процесс может завершиться не сразу)":
        "⛔ <b>Which process should I stop?</b> (SIGTERM, it may not exit right away)",
    "♻️ Перезапустить контейнер <b>{escape}</b>?\nБот внутри будет недоступен несколько секунд.":
        "♻️ Restart container <b>{escape}</b>?\nThe bot inside will be unavailable for a few seconds.",
    "Служба {escape} не входит в action_services в config.yaml":
        "Service {escape} is not in action_services in config.yaml",
    "♻️ Перезапустить службу <b>{escape}</b>?":
        "♻️ Restart service <b>{escape}</b>?",
    "Процесс уже завершился":
        "The process has already exited",
    "⛔ Остановить процесс <b>{escape}</b> (PID {pid})?\n<code>{escape2}</code>":
        "⛔ Stop process <b>{escape}</b> (PID {pid})?\n<code>{escape2}</code>",
    "Снять блокировку с <b>{escape}</b>?":
        "Unblock <b>{escape}</b>?",
    "🚫 Бот пока никого не блокировал.\nЗаблокировать вручную: <code>/ban IP</code>":
        "🚫 The bot hasn't blocked anyone yet.\nBlock manually: <code>/ban IP</code>",
    " (автобан навсегда)":
        " (autoban forever)",
    " (автобан до {local_dt})":
        " (autoban until {local_dt})",
    "✅ Разблокировать {ip}":
        "✅ Unblock {ip}",
    "🚫 <b>Заблокированные ботом IP ({len})</b>\n":
        "🚫 <b>IPs blocked by the bot ({len})</b>\n",
    "🔄 <b>Перезагрузить сервер?</b>\nСервер и все контейнеры будут недоступны 1–2 минуты.":
        "🔄 <b>Reboot the server?</b>\nThe server and all containers will be unavailable for 1–2 minutes.",
    "Да, перезагрузить":
        "Yes, reboot",
    "Это не IP-адрес: {escape}":
        "This is not an IP address: {escape}",
    "Локальные адреса не блокирую":
        "I don't block local addresses",
    "\n⚠️ С этого IP раньше был успешный вход по SSH. Если это вы, не блокируйте.":
        "\n⚠️ There was a successful SSH login from this IP before. If it was you, don't block it.",
    "🚫 Заблокировать все входящие соединения с <b>{escape}</b> (ufw)?{note}\nIP с открытой сейчас SSH-сессией помощник не заблокирует, чтобы не отрезать вас.":
        "🚫 Block all incoming connections from <b>{escape}</b> (ufw)?{note}\nThe helper won't block an IP with an open SSH session, so it can't lock you out.",
    "Формат: /ban 203.0.113.5. Список заблокированных — «Настройки → 🛡 Безопасность».":
        "Format: /ban 203.0.113.5. The list of blocked IPs is in \"Settings → 🛡 Security\".",
    "⌛ Подтверждение устарело, начните заново":
        "⌛ The confirmation has expired, start again",
    "✖️ Отменено: {describe}":
        "✖️ Cancelled: {describe}",
    "Отменено":
        "Cancelled",
    "⚠️ <b>Точно перезагрузить сервер?</b> Это второе и последнее подтверждение.":
        "⚠️ <b>Really reboot the server?</b> This is the second and final confirmation.",
    "🔄 Перезагрузить сейчас":
        "🔄 Reboot now",
    "⏳ Выполняю: {describe}…":
        "⏳ Running: {describe}…",
    "{icon} {describe}: итог — следующим сообщением.":
        "{icon} {describe}: the result follows in the next message.",
    "⏳ Обновление до {arg} запущено. Сначала тесты новой версии, потом перезапуск. Результат пришлю через 1–3 минуты.":
        "⏳ Update to {arg} started. Tests of the new version first, then a restart. I'll send the result in 1–3 minutes.",
    "готово":
        "done",
    "ошибка без вывода":
        "error with no output",
    "автобан истёк: ":
        "autoban expired: ",
    "автобан ({why}): {out}":
        "autoban ({why}): {out}",
    "{n} попыток":
        "{n} attempts",
    "подборщики из одной подсети: ":
        "guessers from one subnet: ",
    "навсегда":
        "forever",
    " (уже банили)":
        " (banned before)",
    "подсеть {target} {dur} ({n} IP подбирали пароль)":
        "subnet {target} {dur} ({n} IPs were guessing passwords)",
    "{target} {dur} ({n} попыток за час)":
        "{target} {dur} ({n} attempts in an hour)",
    "🚫 Автобан: ":
        "🚫 Autoban: ",
    "<b>{escape}</b>\n❌ Не удалось сделать копию бота: {escape2}":
        "<b>{escape}</b>\n❌ Could not back up the bot: {escape2}",
    "❌ Не все копии удалось отправить:\n":
        "❌ Not all backups could be sent:\n",
    "<b>{escape}</b>\n❌ Не удалось проверить копии: {escape2}":
        "<b>{escape}</b>\n❌ Could not check backups: {escape2}",
    "💾 Бэкапы:":
        "💾 Backups:",
    "🚫 Заблокировано IP ботом: {n}":
        "🚫 IPs blocked by the bot: {n}",
    "📈 За 7 дней":
        "📈 Last 7 days",
    "▶️ Мониторинг запущен на {escape}":
        "▶️ Monitoring started on {escape}",
    "⚠️ {load_error}. Состояние начато заново: алерты, известные IP и сроки автобанов сброшены. Заблокированные IP видны в «Безопасность → Заблокированные IP».":
        "⚠️ {load_error}. State was started from scratch: alerts, known IPs and autoban terms were reset. Blocked IPs are listed in \"Security → Blocked IPs\".",
    "Укажите token в {config_path}":
        "Set token in {config_path}",
    "Имя сервера: {name}":
        "Server name: {name}",
    "Имя как в config.yaml: {name}":
        "Name as in config.yaml: {name}",
    'установка обновлений уже идёт':
        'a package upgrade is already running',
    '📦 Обновления пакетов':
        '📦 Package updates',
    '⏳ Установка обновлений запущена ({what}). Результат пришлю, когда закончится, обычно через 1–5 минут.':
        '⏳ Upgrade started ({what}). I will send the result when it finishes, usually in 1–5 minutes.',
    'Нечего устанавливать':
        'Nothing to install',
    'Не удалось обновить списки пакетов: {escape}':
        'Could not refresh package lists: {escape}',
    '📦 Установить {what}: {len} пак.?\n<code>{names}</code>\n\nУстановка идёт в фоне, обычно 1–5 минут. Службы, которые используют обновлённые библиотеки, перезапустятся автоматически (это может быть Docker с контейнерами и сам бот), поэтому бот может ненадолго замолчать. Настройки пакетов не меняются, пакеты не удаляются. Сервер сам не перезагружается: если перезагрузка нужна, бот напишет.':
        '📦 Install {what}: {len} pkg.?\n<code>{names}</code>\n\nThe upgrade runs in the background, usually 1–5 minutes. Services that use the updated libraries are restarted automatically (this may include Docker with its containers and the bot itself), so the bot may go quiet for a moment. Package configs are kept, no packages are removed. The server does not reboot by itself: if a reboot is needed, the bot will tell you.',
    '📦 Показать и установить':
        '📦 Show and install',
    '✅ Да, установить':
        '✅ Yes, install',
    'Обновляю списки пакетов, это может занять минуту…':
        'Refreshing package lists, this may take a minute…',
    '📦 Обновления':
        '📦 Updates',
    "Сервера {name} нет в remote_servers":
        "Server {name} is not in remote_servers",
    "⏳ Установка обновлений на {name} запущена ({what}). Проверить: «📦 Обновления» в карточке сервера.":
        "⏳ Installing updates on {name} started ({what}). Check: \"📦 Updates\" on the server card.",
    "📋 Отчёт":
        "📋 Report",
    "📋 Отчёт о серверах":
        "📋 Server report",
    "Отчёт о серверах за сутки: каждый день в {t}":
        "Server report for 24 hours: every day at {t}",
    "Отчёт о серверах за сутки: выкл":
        "Server report for 24 hours: off",
    '💰 Оплата':
        '💰 Billing',
    '📣 Хостинги':
        '📣 Hosting',
    '📦 Тарифы':
        '📦 Plans',
    "Подтвердите кнопкой «🔄 Перезагрузить сейчас»":
        "Confirm with the «🔄 Reboot now» button",
    "⚠️ settings.json был повреждён ({err}), сохранён как settings.json.bad. Настройки восстановлены из settings.json.bak, последнее изменение из Telegram могло потеряться.":
        "⚠️ settings.json was corrupted ({err}), saved as settings.json.bad. Settings restored from settings.json.bak; the last change made in Telegram may be lost.",
    "⚠️ settings.json был повреждён ({err}), сохранён как settings.json.bad. Настройки из Telegram сброшены к config.yaml.":
        "⚠️ settings.json was corrupted ({err}), saved as settings.json.bad. Settings changed in Telegram were reset to config.yaml.",
    "🧰 <b>Действия</b>\nНа каком сервере?":
        "🧰 <b>Actions</b>\nOn which server?",
    "На сервере {name}: <code>/ban 203.0.113.5 {name}</code>":
        "On server {name}: <code>/ban 203.0.113.5 {name}</code>",
    "🖥 Сервер {name}: добавьте его имя к команде — /status {name}, /procs {name}, /logs {name}, /actions {name}, /ban IP {name}":
        "🖥 Server {name}: add its name to a command — /status {name}, /procs {name}, /logs {name}, /actions {name}, /ban IP {name}",
    "🖥 Серверы":
        "🖥 Servers",
    "⬅️ Все серверы":
        "⬅️ All servers",
    "нет связи":
        "no connection",
    "⚙️ Службы и логи":
        "⚙️ Services and logs",
    "диск {n:.0f}%":
        "disk {n:.0f}%",
    "алертов: {n}":
        "alerts: {n}",
    "🖥 <b>Серверы</b>":
        "🖥 <b>Servers</b>",
    "🌐 сутки ↓ {drx} ↑ {dtx} · месяц ↓ {mrx} ↑ {mtx}":
        "🌐 day ↓ {drx} ↑ {dtx} · month ↓ {mrx} ↑ {mtx}",
    "Проверяю образы, это до минуты…":
        "Checking images, up to a minute…",
    "Меряю скорость…":
        "Measuring speed…",
    "🚀 Тест скорости":
        "🚀 Speed test",
    "⏳ Задержано на {n} мин: не было связи с Telegram":
        "⏳ Delayed by {n} min: no connection to Telegram",
    "📜 <b>Журнал действий за неделю</b>":
        "📜 <b>Action log for the week</b>",
    "Всего {n}: из Telegram — {m}, сам бот — {a} (из них блокировок IP — {b}). С ошибкой — {e}.":
        "Total {n}: from Telegram — {m}, by the bot itself — {a} (IP bans among them — {b}). Failed — {e}.",
    "За неделю действий не было.":
        "No actions this week.",
    "Ошибки автоматических действий:":
        "Automatic action errors:",
    "Последние {n} из Telegram:":
        "Last {n} from Telegram:",
    '🩹 Автообновления:':
        '🩹 Automatic updates:',
    '🗂 Скрипты копий:':
        '🗂 Backup scripts:',
    '🧹 Очистка':
        '🧹 Cleanup',
}
