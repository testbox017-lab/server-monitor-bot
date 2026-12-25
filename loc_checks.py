"""Переводы: Проверки и алерты (checks, security, access, probes, images, statusfeed, smart, autoupd, silence, statusfiles).

Ключ — русская строка из кода, значение — перевод. Собираются в locales.py."""

UK = {
    "помощник на сервере не обновлён (нет такой команды)":
        "помічник на сервері не оновлено (немає такої команди)",
    "docker недоступен":
        "docker недоступний",
    "Б":
        "Б",
    "КБ":
        "КБ",
    "МБ":
        "МБ",
    "ГБ":
        "ГБ",
    "ТБ":
        "ТБ",
    "{n:.1f} ПБ":
        "{n:.1f} ПБ",
    "{d} д":
        "{d} д",
    "{h} ч":
        "{h} год",
    "🐳 Контейнеры:":
        "🐳 Контейнери:",
    "📜 Не удалось получить логи {escape} (нет контейнера или доступа к docker)":
        "📜 Не вдалося отримати логи {escape} (немає контейнера або доступу до docker)",
    "📜 Не удалось получить логи службы {escape} (нет службы или доступа к журналу)":
        "📜 Не вдалося отримати логи служби {escape} (немає служби або доступу до журналу)",
    "(пусто)":
        "(порожньо)",
    "📜 <b>{escape}</b>, последние {tail} строк\n<pre>{escape2}</pre>":
        "📜 <b>{escape}</b>, останні {tail} рядків\n<pre>{escape2}</pre>",
    "{icon} процесс {escape}: {v}":
        "{icon} процес {escape}: {v}",
    "запущен ({n})":
        "запущено ({n})",
    "не найден":
        "не знайдено",
    "перезапусков: {restarts}":
        "перезапусків: {restarts}",
    "{name} был повреждён ({name2}), сохранён как {name3}":
        "{name} був пошкоджений ({name2}), збережено як {name3}",
    "необычная нагрузка ":
        "незвичне навантаження ",
    "копии на ПК":
        "копії на ПК",
    "🗂 Заканчиваются inode (файлы) на {path}":
        "🗂 Закінчуються inode (файли) на {path}",
    "🌡 Перегрев {name}: {t:.0f}°C (порог {temp}°C)":
        "🌡 Перегрів {name}: {t:.0f}°C (поріг {temp}°C)",
    "❌ Процесс {proc} не найден":
        "❌ Процес {proc} не знайдено",
    "⏰ Всё ещё не решено ({mins} мин): {problem}":
        "⏰ Досі не вирішено ({mins} хв): {problem}",
    " (в {t}, пока уведомления были выключены)":
        " (о {t}, поки сповіщення були вимкнені)",
    "✅ Восстановлено: {key_label}":
        "✅ Відновлено: {key_label}",
    "💥 OOM killer убил процесс(ы): {v}. Не хватило памяти (swap на сервере нет).":
        "💥 OOM killer убив процес(и): {v}. Не вистачило пам'яті (swap на сервері немає).",
    "🗑 Контейнер удалён, не слежу за ним, пока не появится снова: ":
        "🗑 Контейнер видалено, не стежу за ним, доки не з'явиться знову: ",
    "🗑 Контейнеры удалены больше суток назад, больше не слежу: ":
        "🗑 Контейнери видалено понад добу тому, більше не стежу: ",
    " (у бота связь пропадала в {fmt_local})":
        " (у бота зв'язок зникав о {fmt_local})",
    "🔄 Сервер перезагружался, аптайм {fmt_duration}":
        "🔄 Сервер перезавантажувався, аптайм {fmt_duration}",
    "📋 <b>Сводка за сутки</b>":
        "📋 <b>Зведення за добу</b>",
    "Пик CPU: {cpu:.0f}% в {fmt_local}, в среднем {cpu_avg:.0f}%":
        "Пік CPU: {cpu:.0f}% о {fmt_local}, у середньому {cpu_avg:.0f}%",
    "Пик RAM: {ram:.0f}% в {fmt_local}":
        "Пік RAM: {ram:.0f}% о {fmt_local}",
    "Диск: {disk_from:.1f}% → {disk_to:.1f}%":
        "Диск: {disk_from:.1f}% → {disk_to:.1f}%",
    "Трафик за сутки: ↓ {fmt_bytes} ↑ {fmt_bytes2}":
        "Трафік за добу: ↓ {fmt_bytes} ↑ {fmt_bytes2}",
    "⚠️ При текущем темпе диск заполнится примерно через {days:.0f} дн.":
        "⚠️ За поточного темпу диск заповниться приблизно за {days:.0f} дн.",
    "Перезапусков контейнеров: {len}":
        "Перезапусків контейнерів: {len}",
    "Алертов за 24 ч: {len}":
        "Алертів за 24 год: {len}",
    "Сейчас активны: ":
        "Зараз активні: ",
    "HTTP {code}, но на странице нет «{expect}»":
        "HTTP {code}, але на сторінці немає «{expect}»",
    "порт открыт":
        "порт відкритий",
    "нет команды ping":
        "немає команди ping",
    "отвечает":
        "відповідає",
    "не отвечает на ping":
        "не відповідає на ping",
    "нет ответа (таймаут)":
        "немає відповіді (тайм-аут)",
    "имя не найдено в DNS":
        "ім'я не знайдено в DNS",
    "соединение отклонено":
        "з'єднання відхилено",
    "ошибка SSL-сертификата: {v}":
        "помилка SSL-сертифіката: {v}",
    "непонятная цель":
        "незрозуміла ціль",
    "нет результата":
        "немає результату",
    "🌐 Не отвечает {raw}: {detail}":
        "🌐 Не відповідає {raw}: {detail}",
    "🔒 SSL-сертификат {k} истёк! Браузеры уже показывают ошибку.":
        "🔒 SSL-сертифікат {k} закінчився! Браузери вже показують помилку.",
    "🔒 SSL-сертификат {k} истекает через {days:.0f} дн. Пора продлить.":
        "🔒 SSL-сертифікат {k} закінчується через {days:.0f} дн. Час продовжити.",
    "🌐 <b>Проверки снаружи</b>":
        "🌐 <b>Перевірки ззовні</b>",
    "⏳ {escape} — ждёт проверки":
        "⏳ {escape} — чекає перевірки",
    ", {ms} мс":
        ", {ms} мс",
    ", SSL ещё {d:.0f} дн.":
        ", SSL ще {d:.0f} дн.",
    "{days} дн.":
        "{days} дн.",
    "{hours} ч":
        "{hours} год",
    "на {days} дн.":
        "на {days} дн.",
    "на {hours} ч":
        "на {hours} год",
    "🛡 Подбор пароля SSH: {total} попыток с {len} IP. Больше всего: {top}":
        "🛡 Підбір пароля SSH: {total} спроб з {len} IP. Найбільше: {top}",
    "  Сейчас в автобане: {len} (подсетей: {sum})":
        "  Зараз в автобані: {len} (підмереж: {sum})",
    "🧐 Необычно высокая {NAMES} для этого времени: {value:.0f}%, обычно в этот час около {mean:.0f}%":
        "🧐 Незвично високе навантаження {NAMES} для цього часу: {value:.0f}%, зазвичай цієї години близько {mean:.0f}%",
    "📈 Память растёт: +{v:.0f}% за 6 ч, сейчас {last:.0f}%. При таком темпе закончится примерно через {max:.0f} ч.":
        "📈 Пам'ять зростає: +{v:.0f}% за 6 год, зараз {last:.0f}%. За такого темпу закінчиться приблизно за {max:.0f} год.",
    " Больше всех памяти занимает {top} ({fmt_bytes}).":
        " Найбільше пам'яті займає {top} ({fmt_bytes}).",
    '📦 Доступны обновления Ubuntu: {len} ({names})':
        '📦 Доступні оновлення Ubuntu: {len} ({names})',
    '. Всего обновлений: {len}':
        '. Усього оновлень: {len}',
    "связь":
        "зв'язок",
    "агент":
        "агент",
    "🚫 Заблокировано ботом: {n} (автобан {auto}, вручную {manual})":
        "🚫 Заблоковано ботом: {n} (автобан {auto}, вручну {manual})",
    "❌ Служба {svc} упала (failed)":
        "❌ Служба {svc} впала (failed)",
    "🕒 Часы сервера не синхронизируются (NTP): время может уходить":
        "🕒 Годинник сервера не синхронізується (NTP): час може відходити",
    "часы сервера":
        "годинник сервера",
    "🐳 Контейнер {c} открыт наружу: {ports}. Docker обходит ufw: его правила и бан по IP этот порт не закрывают. Если снаружи доступ не нужен, опубликуйте порт только на 127.0.0.1 (в compose: «127.0.0.1:{p}:…»).":
        "🐳 Контейнер {c} відкритий назовні: {ports}. Docker обходить ufw: його правила й бан за IP цей порт не закривають. Якщо доступ ззовні не потрібен, опублікуйте порт лише на 127.0.0.1 (у compose: «127.0.0.1:{p}:…»).",
    "{sign} ключ SSH для {user}: {type} {fp}":
        "{sign} ключ SSH для {user}: {type} {fp}",
    " (с ограничениями: {opts})":
        " (з обмеженнями: {opts})",
    "➕ новый пользователь со входом: {u}":
        "➕ новий користувач із входом: {u}",
    "➖ пользователь больше не может входить: {u}":
        "➖ користувач більше не може входити: {u}",
    "⚠️ ещё один пользователь с правами root (uid 0): {u}":
        "⚠️ ще один користувач із правами root (uid 0): {u}",
    "➕ {u} в группе {g}":
        "➕ {u} у групі {g}",
    "➖ {u} больше не в группе {g}":
        "➖ {u} більше не в групі {g}",
    "➕ новый файл sudo: {f}":
        "➕ новий файл sudo: {f}",
    "➖ удалён файл sudo: {f}":
        "➖ видалено файл sudo: {f}",
    "✏️ изменён файл sudo: {f}":
        "✏️ змінено файл sudo: {f}",
    "\n… и ещё {n}":
        "\n… і ще {n}",
    "🔑 Изменился доступ к серверу:":
        "🔑 Змінився доступ до сервера:",
    "Если это не вы — проверьте сервер.":
        "Якщо це не ви — перевірте сервер.",
    '📣 <b>Новости хостингов</b>\nЛенты не настроены: добавьте status_feeds в config.yaml (см. README).':
        '📣 <b>Новини хостингів</b>\nСтрічки не налаштовано: додайте status_feeds у config.yaml (див. README).',
    '📣 <b>Новости хостингов</b>':
        '📣 <b>Новини хостингів</b>',
    '⚠️ страница не ответила, показано на {t}':
        '⚠️ сторінка не відповіла, показано на {t}',
    '<b>{name}</b>: страница статуса не открылась':
        '<b>{name}</b>: сторінка статусу не відкрилася',
    '✅ По вашим серверам сбоев и работ нет':
        '✅ По ваших серверах збоїв і робіт немає',
    '✅ {scope} сбоев и работ нет':
        '✅ {scope} збоїв і робіт немає',
    'Новые записи и обновления бот присылает сам. Обновлено {t}':
        'Нові записи й оновлення бот надсилає сам. Оновлено {t}',
    '📣 <b>{name}</b>: новость на странице статуса':
        '📣 <b>{name}</b>: новина на сторінці статусу',
    '🔄 <b>{name}</b>: обновление на странице статуса':
        '🔄 <b>{name}</b>: оновлення на сторінці статусу',
    ", SSL истёк":
        ", SSL сплив",
    "🐳 <b>Новые версии образов Docker</b>":
        "🐳 <b>Нові версії образів Docker</b>",
    "Обновить — кнопкой ниже: бот скачает образ и пересоздаст контейнер, у баз данных сначала сделает дамп. Вручную: в папке проекта <code>docker compose pull</code>, затем <code>docker compose up -d</code>.":
        "Оновити — кнопкою нижче: бот завантажить образ і перестворить контейнер, для баз даних спочатку зробить дамп. Вручну: у теці проєкту <code>docker compose pull</code>, потім <code>docker compose up -d</code>.",
    "🐳 <b>Образы Docker</b>":
        "🐳 <b>Образи Docker</b>",
    "Контейнеров нет.":
        "Контейнерів немає.",
    "{name}: не удалось узнать ({err})":
        "{name}: не вдалося дізнатися ({err})",
    "есть новая версия":
        "є нова версія",
    "новый образ скачан, контейнер на старом":
        "новий образ завантажено, контейнер на старому",
    "актуален":
        "актуальний",
    "собран на сервере":
        "зібраний на сервері",
    "закреплён по digest":
        "закріплений за digest",
    "реестр не ответил: {err}":
        "реєстр не відповів: {err}",
    "реестр не отдал digest":
        "реєстр не віддав digest",
    "💽 Диск / заполнится примерно через {d:.0f} дн.: сейчас занято {last:.0f}%, растёт на {v:.1f}% в сутки (по последним 7 дням).":
        "💽 Диск / заповниться приблизно через {d:.0f} дн.: зараз зайнято {last:.0f}%, зростає на {v:.1f}% на добу (за останні 7 днів).",
    '⚠️ Автообновления выключены: обновления безопасности сами не ставятся. Включить: <code>sudo dpkg-reconfigure -plow unattended-upgrades</code>':
        '⚠️ Автооновлення вимкнені: оновлення безпеки самі не встановлюються. Увімкнути: <code>sudo dpkg-reconfigure -plow unattended-upgrades</code>',
    '🩹 Автообновления не запускались {n} дн. (последний раз {d}). Проверьте таймер apt-daily-upgrade.timer':
        '🩹 Автооновлення не запускалися {n} дн. (останній раз {d}). Перевірте таймер apt-daily-upgrade.timer',
    '❌ Автообновления {d} закончились с ошибкой: {why}':
        '❌ Автооновлення {d} завершилися з помилкою: {why}',
    '{s}: выключены':
        '{s}: вимкнені',
    '{s}: запусков ещё не было':
        '{s}: запусків ще не було',
    ', поставлено пакетов: {n}':
        ', встановлено пакетів: {n}',
    'итог службы: {r}':
        'результат служби: {r}',
    '{s}: последний запуск {d}':
        '{s}: останній запуск {d}',
    '{n} ч':
        '{n} год',
    '{n} мин':
        '{n} хв',
    '🔇 {name} молчит уже {ago}: последняя строка лога {when}. Процесс работает, но, похоже, ничего не делает — проверьте бота':
        '🔇 {name} мовчить уже {ago}: останній рядок логу {when}. Процес працює, але, схоже, нічого не робить — перевірте бота',
    '🔊 {name} снова пишет в лог':
        '🔊 {name} знову пише в лог',
    '🗂 {name}: ❌ {line}':
        '🗂 {name}: ❌ {line}',
    '🗂 {name}: ⏰ файл статуса не обновлялся {h} ч (с {d}) — скрипт, похоже, перестал запускаться':
        '🗂 {name}: ⏰ файл статусу не оновлювався {h} год (з {d}) — скрипт, схоже, перестав запускатися',
    '✅ {name}: снова в порядке — {line}':
        '✅ {name}: знову в порядку — {line}',
    '{name}: файла ещё нет (скрипт не запускался)':
        '{name}: файлу ще немає (скрипт не запускався)',
    "⬆️ Обновить {name}":
        "⬆️ Оновити {name}",
    "⬆️ <b>Обновить контейнер {name}</b> на {server}?":
        "⬆️ <b>Оновити контейнер {name}</b> на {server}?",
    "Бот скачает новую версию образа (docker compose pull) и пересоздаст только этот сервис (docker compose up -d). Контейнер будет недоступен несколько секунд.":
        "Бот завантажить нову версію образу (docker compose pull) і перестворить лише цей сервіс (docker compose up -d). Контейнер буде недоступний кілька секунд.",
    "🗄 Это база данных: перед пересозданием будет дамп в /var/backups/monitor-image-update. Не удался дамп — контейнер не трогаем.":
        "🗄 Це база даних: перед перестворенням буде дамп у /var/backups/monitor-image-update. Якщо дамп не вдався — контейнер не чіпаємо.",
    "Если новой версии на самом деле нет, контейнер не перезапускается.":
        "Якщо нової версії насправді немає, контейнер не перезапускається.",
    "контейнер запущен не через docker compose, обновите его вручную":
        "контейнер запущено не через docker compose, оновіть його вручну",
    "уже идёт обновление другого образа, попробуйте позже":
        "вже йде оновлення іншого образу, спробуйте пізніше",
    "контейнер не найден":
        "контейнер не знайдено",
    "не удалось скачать образ":
        "не вдалося завантажити образ",
    "не удалось пересоздать контейнер":
        "не вдалося перестворити контейнер",
    "новый контейнер не заработал":
        "новий контейнер не запрацював",
    "контейнер не пересоздан и работает на прежнем образе":
        "контейнер не перестворено, він працює на попередньому образі",
    "база не работает, дамп сделать нельзя — не обновляю":
        "база не працює, дамп зробити неможливо — не оновлюю",
    "Образ: {image}":
        "Образ: {image}",
    "Новой версии нет: скачанный образ тот же, контейнер не перезапускался.":
        "Нової версії немає: завантажений образ той самий, контейнер не перезапускався.",
    "⚠️ Новый образ скачан, но контейнер не пересоздан: он работает на прежнем образе ({id}).":
        "⚠️ Новий образ завантажено, але контейнер не перестворено: він працює на попередньому образі ({id}).",
    "Было: {old} → стало: {new}":
        "Було: {old} → стало: {new}",
    "Дамп базы: {path} ({size})":
        "Дамп бази: {path} ({size})",
    "Контейнер: {state}":
        "Контейнер: {state}",
    "Ошибка: {err}":
        "Помилка: {err}",
    "Контейнер не трогали.":
        "Контейнер не чіпали.",
    "Прежний образ остался на сервере (ID {id}).":
        "Попередній образ лишився на сервері (ID {id}).",
    "Шаги: {steps}":
        "Кроки: {steps}",
}

EN = {
    "помощник на сервере не обновлён (нет такой команды)":
        "the helper on the server is not updated (no such command)",
    "docker недоступен":
        "docker is unavailable",
    "Б":
        "B",
    "КБ":
        "KB",
    "МБ":
        "MB",
    "ГБ":
        "GB",
    "ТБ":
        "TB",
    "{n:.1f} ПБ":
        "{n:.1f} PB",
    "{d} д":
        "{d} d",
    "{h} ч":
        "{h} h",
    "🐳 Контейнеры:":
        "🐳 Containers:",
    "📜 Не удалось получить логи {escape} (нет контейнера или доступа к docker)":
        "📜 Could not get logs for {escape} (no such container or no access to docker)",
    "📜 Не удалось получить логи службы {escape} (нет службы или доступа к журналу)":
        "📜 Could not get logs for service {escape} (no such service or no access to the journal)",
    "(пусто)":
        "(empty)",
    "📜 <b>{escape}</b>, последние {tail} строк\n<pre>{escape2}</pre>":
        "📜 <b>{escape}</b>, last {tail} lines\n<pre>{escape2}</pre>",
    "{icon} процесс {escape}: {v}":
        "{icon} process {escape}: {v}",
    "запущен ({n})":
        "running ({n})",
    "не найден":
        "not found",
    "перезапусков: {restarts}":
        "restarts: {restarts}",
    "{name} был повреждён ({name2}), сохранён как {name3}":
        "{name} was corrupted ({name2}), saved as {name3}",
    "необычная нагрузка ":
        "unusual load ",
    "копии на ПК":
        "backups on the PC",
    "🗂 Заканчиваются inode (файлы) на {path}":
        "🗂 Running out of inodes (files) on {path}",
    "🌡 Перегрев {name}: {t:.0f}°C (порог {temp}°C)":
        "🌡 Overheating {name}: {t:.0f}°C (threshold {temp}°C)",
    "❌ Процесс {proc} не найден":
        "❌ Process {proc} not found",
    "⏰ Всё ещё не решено ({mins} мин): {problem}":
        "⏰ Still unresolved ({mins} min): {problem}",
    " (в {t}, пока уведомления были выключены)":
        " (at {t}, while notifications were off)",
    "✅ Восстановлено: {key_label}":
        "✅ Recovered: {key_label}",
    "💥 OOM killer убил процесс(ы): {v}. Не хватило памяти (swap на сервере нет).":
        "💥 OOM killer killed process(es): {v}. Out of memory (the server has no swap).",
    "🗑 Контейнер удалён, не слежу за ним, пока не появится снова: ":
        "🗑 Container removed, not watching it until it appears again: ",
    "🗑 Контейнеры удалены больше суток назад, больше не слежу: ":
        "🗑 Containers removed more than a day ago, no longer watching: ",
    " (у бота связь пропадала в {fmt_local})":
        " (the bot lost connection at {fmt_local})",
    "🔄 Сервер перезагружался, аптайм {fmt_duration}":
        "🔄 The server rebooted, uptime {fmt_duration}",
    "📋 <b>Сводка за сутки</b>":
        "📋 <b>Daily summary</b>",
    "Пик CPU: {cpu:.0f}% в {fmt_local}, в среднем {cpu_avg:.0f}%":
        "CPU peak: {cpu:.0f}% at {fmt_local}, average {cpu_avg:.0f}%",
    "Пик RAM: {ram:.0f}% в {fmt_local}":
        "RAM peak: {ram:.0f}% at {fmt_local}",
    "Диск: {disk_from:.1f}% → {disk_to:.1f}%":
        "Disk: {disk_from:.1f}% → {disk_to:.1f}%",
    "Трафик за сутки: ↓ {fmt_bytes} ↑ {fmt_bytes2}":
        "Traffic for the day: ↓ {fmt_bytes} ↑ {fmt_bytes2}",
    "⚠️ При текущем темпе диск заполнится примерно через {days:.0f} дн.":
        "⚠️ At the current rate the disk will be full in about {days:.0f} days",
    "Перезапусков контейнеров: {len}":
        "Container restarts: {len}",
    "Алертов за 24 ч: {len}":
        "Alerts in 24 h: {len}",
    "Сейчас активны: ":
        "Active now: ",
    "HTTP {code}, но на странице нет «{expect}»":
        "HTTP {code}, but the page has no \"{expect}\"",
    "порт открыт":
        "port is open",
    "нет команды ping":
        "no ping command",
    "отвечает":
        "responding",
    "не отвечает на ping":
        "not responding to ping",
    "нет ответа (таймаут)":
        "no response (timeout)",
    "имя не найдено в DNS":
        "name not found in DNS",
    "соединение отклонено":
        "connection refused",
    "ошибка SSL-сертификата: {v}":
        "SSL certificate error: {v}",
    "непонятная цель":
        "unrecognized target",
    "нет результата":
        "no result",
    "🌐 Не отвечает {raw}: {detail}":
        "🌐 {raw} is down: {detail}",
    "🔒 SSL-сертификат {k} истёк! Браузеры уже показывают ошибку.":
        "🔒 The SSL certificate of {k} has expired! Browsers already show an error.",
    "🔒 SSL-сертификат {k} истекает через {days:.0f} дн. Пора продлить.":
        "🔒 The SSL certificate of {k} expires in {days:.0f} days. Time to renew.",
    "🌐 <b>Проверки снаружи</b>":
        "🌐 <b>External checks</b>",
    "⏳ {escape} — ждёт проверки":
        "⏳ {escape}: waiting for a check",
    ", {ms} мс":
        ", {ms} ms",
    ", SSL ещё {d:.0f} дн.":
        ", SSL {d:.0f} more days",
    "{days} дн.":
        "{days} d",
    "{hours} ч":
        "{hours} h",
    "на {days} дн.":
        "for {days} days",
    "на {hours} ч":
        "for {hours} h",
    "🛡 Подбор пароля SSH: {total} попыток с {len} IP. Больше всего: {top}":
        "🛡 SSH password guessing: {total} attempts from {len} IPs. Most active: {top}",
    "  Сейчас в автобане: {len} (подсетей: {sum})":
        "  In autoban now: {len} (subnets: {sum})",
    "🧐 Необычно высокая {NAMES} для этого времени: {value:.0f}%, обычно в этот час около {mean:.0f}%":
        "🧐 Unusually high {NAMES} for this time: {value:.0f}%, usually about {mean:.0f}% at this hour",
    "📈 Память растёт: +{v:.0f}% за 6 ч, сейчас {last:.0f}%. При таком темпе закончится примерно через {max:.0f} ч.":
        "📈 Memory is growing: +{v:.0f}% in 6 h, now {last:.0f}%. At this rate it will run out in about {max:.0f} h.",
    " Больше всех памяти занимает {top} ({fmt_bytes}).":
        " The biggest memory user is {top} ({fmt_bytes}).",
    '📦 Доступны обновления Ubuntu: {len} ({names})':
        '📦 Ubuntu updates available: {len} ({names})',
    '. Всего обновлений: {len}':
        '. Total updates: {len}',
    "связь":
        "connection",
    "агент":
        "agent",
    "🚫 Заблокировано ботом: {n} (автобан {auto}, вручную {manual})":
        "🚫 Blocked by the bot: {n} (auto-ban {auto}, manual {manual})",
    "❌ Служба {svc} упала (failed)":
        "❌ Service {svc} failed",
    "🕒 Часы сервера не синхронизируются (NTP): время может уходить":
        "🕒 Server clock is not synchronized (NTP): time may drift",
    "часы сервера":
        "server clock",
    "🐳 Контейнер {c} открыт наружу: {ports}. Docker обходит ufw: его правила и бан по IP этот порт не закрывают. Если снаружи доступ не нужен, опубликуйте порт только на 127.0.0.1 (в compose: «127.0.0.1:{p}:…»).":
        "🐳 Container {c} is exposed to the internet: {ports}. Docker bypasses ufw: its rules and IP bans do not close this port. If outside access is not needed, publish the port on 127.0.0.1 only (in compose: \"127.0.0.1:{p}:…\").",
    "{sign} ключ SSH для {user}: {type} {fp}":
        "{sign} SSH key for {user}: {type} {fp}",
    " (с ограничениями: {opts})":
        " (restricted: {opts})",
    "➕ новый пользователь со входом: {u}":
        "➕ new user who can log in: {u}",
    "➖ пользователь больше не может входить: {u}":
        "➖ user can no longer log in: {u}",
    "⚠️ ещё один пользователь с правами root (uid 0): {u}":
        "⚠️ another user with root rights (uid 0): {u}",
    "➕ {u} в группе {g}":
        "➕ {u} added to group {g}",
    "➖ {u} больше не в группе {g}":
        "➖ {u} removed from group {g}",
    "➕ новый файл sudo: {f}":
        "➕ new sudo file: {f}",
    "➖ удалён файл sudo: {f}":
        "➖ sudo file removed: {f}",
    "✏️ изменён файл sudo: {f}":
        "✏️ sudo file changed: {f}",
    "\n… и ещё {n}":
        "\n… and {n} more",
    "🔑 Изменился доступ к серверу:":
        "🔑 Server access changed:",
    "Если это не вы — проверьте сервер.":
        "If this was not you, check the server.",
    '📣 <b>Новости хостингов</b>\nЛенты не настроены: добавьте status_feeds в config.yaml (см. README).':
        '📣 <b>Hosting status news</b>\nNo feeds set up: add status_feeds to config.yaml (see README).',
    '📣 <b>Новости хостингов</b>':
        '📣 <b>Hosting status news</b>',
    '⚠️ страница не ответила, показано на {t}':
        '⚠️ the page did not answer, showing data from {t}',
    '<b>{name}</b>: страница статуса не открылась':
        '<b>{name}</b>: the status page did not open',
    '✅ По вашим серверам сбоев и работ нет':
        '✅ No outages or maintenance for your servers',
    '✅ {scope} сбоев и работ нет':
        '✅ {scope}: no outages or maintenance',
    'Новые записи и обновления бот присылает сам. Обновлено {t}':
        'The bot sends new entries and updates by itself. Updated {t}',
    '📣 <b>{name}</b>: новость на странице статуса':
        '📣 <b>{name}</b>: news on the status page',
    '🔄 <b>{name}</b>: обновление на странице статуса':
        '🔄 <b>{name}</b>: update on the status page',
    ", SSL истёк":
        ", SSL expired",
    "🐳 <b>Новые версии образов Docker</b>":
        "🐳 <b>New Docker image versions</b>",
    "Обновить — кнопкой ниже: бот скачает образ и пересоздаст контейнер, у баз данных сначала сделает дамп. Вручную: в папке проекта <code>docker compose pull</code>, затем <code>docker compose up -d</code>.":
        "To update, use the button below: the bot pulls the image and recreates the container, dumping databases first. Manually: in the project folder run <code>docker compose pull</code>, then <code>docker compose up -d</code>.",
    "🐳 <b>Образы Docker</b>":
        "🐳 <b>Docker images</b>",
    "Контейнеров нет.":
        "No containers.",
    "{name}: не удалось узнать ({err})":
        "{name}: could not check ({err})",
    "есть новая версия":
        "new version available",
    "новый образ скачан, контейнер на старом":
        "new image pulled, the container still runs the old one",
    "актуален":
        "up to date",
    "собран на сервере":
        "built on the server",
    "закреплён по digest":
        "pinned by digest",
    "реестр не ответил: {err}":
        "registry did not answer: {err}",
    "реестр не отдал digest":
        "registry returned no digest",
    "💽 Диск / заполнится примерно через {d:.0f} дн.: сейчас занято {last:.0f}%, растёт на {v:.1f}% в сутки (по последним 7 дням).":
        "💽 Disk / will fill up in about {d:.0f} days: {last:.0f}% used now, growing {v:.1f}% a day (over the last 7 days).",
    '⚠️ Автообновления выключены: обновления безопасности сами не ставятся. Включить: <code>sudo dpkg-reconfigure -plow unattended-upgrades</code>':
        '⚠️ Automatic updates are off: security updates are not installed by themselves. To enable: <code>sudo dpkg-reconfigure -plow unattended-upgrades</code>',
    '🩹 Автообновления не запускались {n} дн. (последний раз {d}). Проверьте таймер apt-daily-upgrade.timer':
        '🩹 Automatic updates have not run for {n} days (last time {d}). Check the apt-daily-upgrade.timer',
    '❌ Автообновления {d} закончились с ошибкой: {why}':
        '❌ Automatic updates on {d} ended with an error: {why}',
    '{s}: выключены':
        '{s}: off',
    '{s}: запусков ещё не было':
        '{s}: no runs yet',
    ', поставлено пакетов: {n}':
        ', packages installed: {n}',
    'итог службы: {r}':
        'service result: {r}',
    '{s}: последний запуск {d}':
        '{s}: last run {d}',
    '{n} ч':
        '{n} h',
    '{n} мин':
        '{n} min',
    '🔇 {name} молчит уже {ago}: последняя строка лога {when}. Процесс работает, но, похоже, ничего не делает — проверьте бота':
        '🔇 {name} has been silent for {ago}: last log line {when}. The process is running but seems to be doing nothing — check the bot',
    '🔊 {name} снова пишет в лог':
        '🔊 {name} is writing to the log again',
    '🗂 {name}: ❌ {line}':
        '🗂 {name}: ❌ {line}',
    '🗂 {name}: ⏰ файл статуса не обновлялся {h} ч (с {d}) — скрипт, похоже, перестал запускаться':
        '🗂 {name}: ⏰ the status file has not changed for {h} h (since {d}) — the script seems to have stopped running',
    '✅ {name}: снова в порядке — {line}':
        '✅ {name}: back to normal — {line}',
    '{name}: файла ещё нет (скрипт не запускался)':
        '{name}: no file yet (the script has not run)',
    "⬆️ Обновить {name}":
        "⬆️ Update {name}",
    "⬆️ <b>Обновить контейнер {name}</b> на {server}?":
        "⬆️ <b>Update container {name}</b> on {server}?",
    "Бот скачает новую версию образа (docker compose pull) и пересоздаст только этот сервис (docker compose up -d). Контейнер будет недоступен несколько секунд.":
        "The bot will pull the new image version (docker compose pull) and recreate only this service (docker compose up -d). The container will be unavailable for a few seconds.",
    "🗄 Это база данных: перед пересозданием будет дамп в /var/backups/monitor-image-update. Не удался дамп — контейнер не трогаем.":
        "🗄 This is a database: it will be dumped to /var/backups/monitor-image-update before recreating. If the dump fails, the container is left alone.",
    "Если новой версии на самом деле нет, контейнер не перезапускается.":
        "If there is actually no new version, the container is not restarted.",
    "контейнер запущен не через docker compose, обновите его вручную":
        "the container was not started with docker compose, update it manually",
    "уже идёт обновление другого образа, попробуйте позже":
        "another image update is running, try again later",
    "контейнер не найден":
        "container not found",
    "не удалось скачать образ":
        "could not pull the image",
    "не удалось пересоздать контейнер":
        "could not recreate the container",
    "новый контейнер не заработал":
        "the new container did not start",
    "контейнер не пересоздан и работает на прежнем образе":
        "the container was not recreated and still runs the previous image",
    "база не работает, дамп сделать нельзя — не обновляю":
        "the database is not running, cannot dump it — not updating",
    "Образ: {image}":
        "Image: {image}",
    "Новой версии нет: скачанный образ тот же, контейнер не перезапускался.":
        "No new version: the pulled image is the same, the container was not restarted.",
    "⚠️ Новый образ скачан, но контейнер не пересоздан: он работает на прежнем образе ({id}).":
        "⚠️ The new image was pulled, but the container was not recreated: it still runs the previous image ({id}).",
    "Было: {old} → стало: {new}":
        "Was: {old} → now: {new}",
    "Дамп базы: {path} ({size})":
        "Database dump: {path} ({size})",
    "Контейнер: {state}":
        "Container: {state}",
    "Ошибка: {err}":
        "Error: {err}",
    "Контейнер не трогали.":
        "The container was not touched.",
    "Прежний образ остался на сервере (ID {id}).":
        "The previous image is still on the server (ID {id}).",
    "Шаги: {steps}":
        "Steps: {steps}",
}
