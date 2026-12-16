"""Переводы: «💰 Оплата», «📦 Тарифы» и тревоги Hetzner API (billing, stock, stock_menu, hzwatch).

Ключ — русская строка из кода, значение — перевод. Собираются в locales.py."""

UK = {
    '{v:.1f} ГБ':
        '{v:.1f} ГБ',
    '{v:.1f} ТБ':
        '{v:.1f} ТБ',
    'за период {p}':
        'за період {p}',
    'в месяц':
        'на місяць',
    'в год':
        'на рік',
    '💰 <b>Оплата серверов</b>':
        '💰 <b>Оплата серверів</b>',
    'Бот может показывать тариф, цену в месяц и дату следующего списания. Для этого нужны ключи API только на чтение: бот ничего не оплачивает и не меняет.':
        'Бот може показувати тариф, ціну на місяць і дату наступного списання. Для цього потрібні ключі API лише на читання: бот нічого не оплачує і не змінює.',
    'После правки config.yaml: <code>sudo systemctl restart monitor-bot</code>':
        'Після зміни config.yaml: <code>sudo systemctl restart monitor-bot</code>',
    '<b>Hetzner</b>: в проекте токена нет серверов':
        '<b>Hetzner</b>: у проєкті токена немає серверів',
    'сервер {v}':
        'сервер {v}',
    'Тариф: {t} ({spec})':
        'Тариф: {t} ({spec})',
    'С начала месяца: {v} ({h} ч)':
        'З початку місяця: {v} ({h} год)',
    'Счёт за месяц Hetzner выставит в начале следующего, ≈ {d}':
        'Рахунок за місяць Hetzner виставить на початку наступного, ≈ {d}',
    '<b>OVH</b>: у аккаунта нет VPS':
        '<b>OVH</b>: в акаунті немає VPS',
    'Последний счёт OVH: {d} — {a}':
        'Останній рахунок OVH: {d} — {a}',
    '❗ Долг OVH: {a}':
        '❗ Борг OVH: {a}',
    '<b>Hetzner</b>: Cloud Console → ваш проект → Security → API tokens → Generate API token, права <b>Read</b>. Токен вписать в config.yaml:':
        '<b>Hetzner</b>: Cloud Console → ваш проєкт → Security → API tokens → Generate API token, права <b>Read</b>. Токен вписати в config.yaml:',
    '<b>OVH</b>: откройте ссылку, войдите в аккаунт OVH, срок (Validity) — Unlimited, права уже заполнены (только GET). Полученные три ключа вписать в config.yaml:':
        '<b>OVH</b>: відкрийте посилання, увійдіть в акаунт OVH, термін (Validity) — Unlimited, права вже заповнені (лише GET). Отримані три ключі вписати в config.yaml:',
    'Hetzner: цены с НДС по данным API. OVH: цена тарифа из API, последний счёт — с НДС. Обновлено {t}':
        'Hetzner: ціни з ПДВ за даними API. OVH: ціна тарифу з API, останній рахунок — з ПДВ. Оновлено {t}',
    'API ответил ошибкой HTTP {status}':
        'API відповів помилкою HTTP {status}',
    'нет связи с API: {e}':
        "немає зв'язку з API: {e}",
    'API прислал непонятный ответ':
        'API надіслав незрозумілу відповідь',
    'IP {v}':
        'IP {v}',
    'бэкапы {v}':
        'бекапи {v}',
    'диски {v}':
        'диски {v}',
    'Цена: {m} в месяц':
        'Ціна: {m} на місяць',
    'Трафик наружу: {used} из {incl}':
        'Трафік назовні: {used} з {incl}',
    'неизвестный endpoint OVH: {e}':
        'невідомий endpoint OVH: {e}',
    'Цена: {p} {per}':
        'Ціна: {p} {per}',
    'Следующее списание: {d} (через {n} дн.)':
        'Наступне списання: {d} (через {n} дн.)',
    'Автопродление: ✅ включено':
        'Автопродовження: ✅ увімкнено',
    'Не настроено: {names} — как подключить: /billing setup':
        'Не налаштовано: {names} — як підключити: /billing setup',
    'ключ не принят или у него нет прав (HTTP {status})':
        'ключ не прийнято або в нього немає прав (HTTP {status})',
    'Тариф: {t}':
        'Тариф: {t}',
    '⚠️ Автопродление выключено: услуга закончится {d}, если не оплатить вручную':
        '⚠️ Автопродовження вимкнено: послуга закінчиться {d}, якщо не оплатити вручну',
    'создать ключи OVH':
        'створити ключі OVH',
    '<b>Hetzner</b>: не удалось узнать: {e}':
        '<b>Hetzner</b>: не вдалося дізнатися: {e}',
    '<b>OVH</b>: не удалось узнать: {e}':
        '<b>OVH</b>: не вдалося дізнатися: {e}',
    '{n} vCPU':
        '{n} vCPU',
    '{n:g} ГБ RAM':
        '{n:g} ГБ RAM',
    '{n} ГБ диск':
        '{n} ГБ диск',
    'Если страница не пускает (так бывает с новыми аккаунтами OVH), подойдёт сервисный аккаунт: вместо трёх ключей <code>client_id</code> и <code>client_secret</code>, как его создать — в README, раздел «Оплата серверов».':
        'Якщо сторінка не пускає (так буває з новими акаунтами OVH), підійде сервісний акаунт: замість трьох ключів <code>client_id</code> і <code>client_secret</code>, як його створити — у README, розділ «Оплата серверів».',
    'OVH не выдал токен сервисного аккаунта':
        'OVH не видав токен сервісного акаунта',
    ', оплата раз в год ≈ {a}':
        ', оплата раз на рік ≈ {a}',
    ', оплата раз в {n} мес. ≈ {a}':
        ', оплата раз на {n} міс. ≈ {a}',
    '⚠️ <b>OVH</b>: через {n} дн. ({d}) закончится оплаченный срок {name}, автопродление выключено — оплатите вручную ≈ {a}':
        '⚠️ <b>OVH</b>: через {n} дн. ({d}) закінчиться оплачений термін {name}, автопродовження вимкнено — оплатіть вручну ≈ {a}',
    '💰 <b>OVH</b>: через {n} дн. ({d}) спишет ≈ {a} за {name}. Проверьте, что на карте хватает денег.':
        '💰 <b>OVH</b>: через {n} дн. ({d}) спише ≈ {a} за {name}. Перевірте, що на картці вистачає грошей.',
    'предоплата':
        'передоплата',
    'ваучер':
        'ваучер',
    'бонус':
        'бонус',
    'депозит':
        'депозит',
    'счёт OVH':
        'рахунок OVH',
    'Остаток на счёте OVH: {list}':
        'Залишок на рахунку OVH: {list}',
    'Остаток на счёте OVH: 0 — списания идут с привязанного способа оплаты':
        "Залишок на рахунку OVH: 0 — списання йдуть з прив'язаного способу оплати",
    'Остаток на счёте Hetzner API не показывает: счёт списывается со способа оплаты в аккаунте':
        'Залишок на рахунку Hetzner API не показує: рахунок списується зі способу оплати в акаунті',
    '✅ Оплачено до {d}':
        '✅ Оплачено до {d}',
    '❗ Оплаченный срок закончился {d}':
        '❗ Оплачений термін закінчився {d}',
    '💰 <b>{p}</b>: через {n} дн. ({d}) спишет ≈ {a} за {name}. Проверьте, что на карте хватает денег.':
        '💰 <b>{p}</b>: через {n} дн. ({d}) спише ≈ {a} за {name}. Перевірте, що на картці вистачає грошей.',
    '⚠️ <b>{p}</b>: через {n} дн. ({d}) закончится оплаченный срок {name}, автопродление выключено — оплатите вручную ≈ {a}':
        '⚠️ <b>{p}</b>: через {n} дн. ({d}) закінчиться оплачений термін {name}, автопродовження вимкнено — оплатіть вручну ≈ {a}',
    '{names}: цена и даты из config.yaml (API счетов у них нет)':
        '{names}: ціна й дати з config.yaml (API рахунків у них немає)',
    '🛒 Заказать {plan}':
        '🛒 Замовити {plan}',
    '☑️ Несколько тарифов':
        '☑️ Кілька тарифів',
    '☑️ Отметьте тарифы — бот напишет, когда станет доступен хоть один. Выбрано: {plans}':
        '☑️ Позначте тарифи — бот напише, коли стане доступним хоча б один. Вибрано: {plans}',
    '⬆️ <b>{p}</b>: сервер {srv} можно перевести на {plans} — ресурсы в {where} появились':
        '⬆️ <b>{p}</b>: сервер {srv} можна перевести на {plans} — ресурси в {where} з’явилися',
    '🟢 <b>{p}</b>: можно заказать {plans} — {where}':
        '🟢 <b>{p}</b>: можна замовити {plans} — {where}',
    '✅ {p} {plan} · {where} — есть: {plans}':
        '✅ {p} {plan} · {where} — є: {plans}',
    '☑️ Несколько локаций':
        '☑️ Кілька локацій',
    '☑️ <b>{p} {plan}</b>: отметьте локации, бот напишет, когда тариф появится хоть в одной из них.':
        '☑️ <b>{p} {plan}</b>: позначте локації, бот напише, коли тариф з’явиться хоча б в одній з них.',
    'Выбрано: {locs}':
        'Вибрано: {locs}',
    '👁 Следить за выбранными ({n})':
        '👁 Стежити за вибраними ({n})',
    '🛒 {p} {plan}':
        '🛒 {p} {plan}',
    'Тариф {plan} не найден':
        'Тариф {plan} не знайдено',
    '⏳ — тариф здесь продаётся, но с Linux сейчас закончился (есть только с Windows).':
        '⏳ — тариф тут продається, але з Linux зараз закінчився (є лише з Windows).',
    'Скрыто {n}: там нет ничего — тариф распродан или здесь не продаётся (API OVH это не различает). Сайт OVH такие локации тоже не показывает.':
        'Приховано {n}: там немає нічого — тариф розпродано або тут не продається (API OVH цього не розрізняє). Сайт OVH такі локації теж не показує.',
    '❌ у OVH — нет ничего: тариф распродан или здесь не продаётся (API это не различает).':
        '❌ в OVH — немає нічого: тариф розпродано або тут не продається (API цього не розрізняє).',
    '👁 Показать все локации ({n})':
        '👁 Показати всі локації ({n})',
    '✅ — можно заказать сейчас, ❌ — нет в наличии.':
        '✅ — можна замовити зараз, ❌ — немає в наявності.',
    '🗑 Убрать':
        '🗑 Прибрати',
    '✏️ Изменить':
        '✏️ Змінити',
    '✏️ Какую запись изменить?':
        '✏️ Який запис змінити?',
    '✏️ <b>Запись {n}</b>':
        '✏️ <b>Запис {n}</b>',
    '📋 Изменить тарифы':
        '📋 Змінити тарифи',
    '📍 Изменить локации':
        '📍 Змінити локації',
    '🔼 Выше':
        '🔼 Вище',
    '🔽 Ниже':
        '🔽 Нижче',
    '💾 Сохранить ({n})':
        '💾 Зберегти ({n})',
    'Сервер {srv} не найден — запись можно только убрать':
        'Сервер {srv} не знайдено — запис можна лише прибрати',
    '✏️ Запись {n} изменена':
        '✏️ Запис {n} змінено',
    '🔄 Проверить сейчас':
        '🔄 Перевірити зараз',
    '⚠️ {e}':
        '⚠️ {e}',
    '🌍 Любая локация':
        '🌍 Будь-яка локація',
    'Этот тариф уже в списке':
        'Цей тариф уже в списку',
    'В каталоге OVH не нашлось тарифов VPS':
        'У каталозі OVH не знайшлося тарифів VPS',
    'В списке уже {n} тарифов — сначала уберите лишние':
        'У списку вже {n} тарифів — спершу приберіть зайві',
    '👁 Добавлено: {p} {plan} · {where}':
        '👁 Додано: {p} {plan} · {where}',
    '🗑 Убрано: {p} {plan} · {where}':
        '🗑 Прибрано: {p} {plan} · {where}',
    'Фалькенштайн':
        'Фалькенштайн',
    'Нюрнберг':
        'Нюрнберг',
    'Хельсинки':
        'Гельсінкі',
    'Эшберн':
        'Ешберн',
    'Хиллсборо':
        'Гіллсборо',
    'Сингапур':
        'Сінгапур',
    'Гравлин':
        'Гравлін',
    'Страсбург':
        'Страсбург',
    'Рубе':
        'Рубе',
    'Монреаль':
        'Монреаль',
    'Варшава':
        'Варшава',
    'Лондон':
        'Лондон',
    'Франкфурт':
        'Франкфурт',
    'Сидней':
        'Сідней',
    'Милан':
        'Мілан',
    'Мумбаи':
        'Мумбаї',
    'Торонто':
        'Торонто',
    'Вирджиния':
        'Вірджинія',
    'Орегон':
        'Орегон',
    '❌ {p} {plan} · {where} — нет в наличии':
        '❌ {p} {plan} · {where} — немає в наявності',
    'любая локация':
        'будь-яка локація',
    '❔ {p} {plan} · {where} — нет в каталоге':
        '❔ {p} {plan} · {where} — немає в каталозі',
    '⚪ {p} {plan} · {where} — не удалось проверить':
        '⚪ {p} {plan} · {where} — не вдалося перевірити',
    '✅ {p} {plan} · {where} — можно заказать':
        '✅ {p} {plan} · {where} — можна замовити',
    '📦 <b>Наличие тарифов</b>':
        '📦 <b>Наявність тарифів</b>',
    'Бот проверяет список раз в {n} мин и пишет, когда тариф появился или закончился.':
        "Бот перевіряє список раз на {n} хв і пише, коли тариф з'явився або закінчився.",
    'Сейчас: {t} ({c} vCPU, {m:g} ГБ RAM, {d} ГБ диск), {loc}':
        'Зараз: {t} ({c} vCPU, {m:g} ГБ RAM, {d} ГБ диск), {loc}',
    '✅ {p} {plan} · есть: {locs}':
        '✅ {p} {plan} · є: {locs}',
    'Проверено {t}. У Contabo API наличия нет.':
        'Перевірено {t}. У Contabo немає API наявності.',
    'Больших тарифов в этой локации нет.':
        'Більших тарифів у цій локації немає.',
    '{mark} {t} — {c} vCPU, {m:g} ГБ RAM, {d} ГБ диск, {price} в месяц':
        '{mark} {t} — {c} vCPU, {m:g} ГБ RAM, {d} ГБ диск, {price} на місяць',
    'нужен токен Hetzner (billing.hetzner_token в config.yaml, права Read)':
        'потрібен токен Hetzner (billing.hetzner_token у config.yaml, права Read)',
    '🟢 <b>{p}</b>: тариф {plan} можно заказать — {locs}':
        '🟢 <b>{p}</b>: тариф {plan} можна замовити — {locs}',
    '🔴 <b>{p}</b>: тариф {plan} пропал из каталога':
        '🔴 <b>{p}</b>: тариф {plan} зник з каталогу',
    '🔴 <b>{p}</b>: тариф {plan} закончился ({where})':
        '🔴 <b>{p}</b>: тариф {plan} закінчився ({where})',
    '🆕 Новый сервер':
        '🆕 Новий сервер',
    '⬆️ Апгрейд текущего':
        '⬆️ Апгрейд поточного',
    '👁 Слежу за апгрейдом: {srv} → {plan}':
        '👁 Стежу за апгрейдом: {srv} → {plan}',
    '⬆️ Апгрейд какого сервера?':
        '⬆️ Апгрейд якого сервера?',
    '🆕 <b>{p} {plan}</b> для нового сервера: в какой локации ждать?':
        '🆕 <b>{p} {plan}</b> для нового сервера: у якій локації чекати?',
    '🆕 <b>Новый сервер</b>: какой хостинг? У Contabo API наличия нет.':
        '🆕 <b>Новий сервер</b>: який хостинг? У Contabo немає API наявності.',
    '🆕 <b>Hetzner</b>: какой тариф для нового сервера?':
        '🆕 <b>Hetzner</b>: який тариф для нового сервера?',
    '🆕 <b>OVH</b>: какой тариф для нового сервера?':
        '🆕 <b>OVH</b>: який тариф для нового сервера?',
    'Сервер не найден в проекте Hetzner':
        'Сервер не знайдено в проєкті Hetzner',
    '🆕 <b>Для нового сервера</b> — тариф можно заказать в локации:':
        '🆕 <b>Для нового сервера</b> — тариф можна замовити в локації:',
    '⬆️ <b>Апгрейд текущего сервера</b> — можно перейти на тариф, не меняя локацию:':
        '⬆️ <b>Апгрейд поточного сервера</b> — можна перейти на тариф, не змінюючи локацію:',
    '⬆️ <b>Апгрейд текущего сервера · {name}</b>':
        '⬆️ <b>Апгрейд поточного сервера · {name}</b>',
    '✅ — можно перейти сейчас, ❌ — в этой локации нет ресурсов. Нажмите тариф, чтобы следить: бот напишет, когда на него можно будет перейти. Сам тариф бот не меняет — переход делается в Hetzner Console (Rescale).':
        '✅ — можна перейти зараз, ❌ — у цій локації немає ресурсів. Натисніть тариф, щоб стежити: бот напише, коли на нього можна буде перейти. Сам тариф бот не змінює — перехід робиться в Hetzner Console (Rescale).',
    'пока ничего — кнопка «🆕 Новый сервер»':
        'поки нічого — кнопка «🆕 Новий сервер»',
    'пока ничего — кнопка «⬆️ Апгрейд текущего»':
        'поки нічого — кнопка «⬆️ Апгрейд поточного»',
    '⬆️ <b>{p}</b>: сервер {srv} можно перевести на тариф {plan} — ресурсы в {locs} появились':
        "⬆️ <b>{p}</b>: сервер {srv} можна перевести на тариф {plan} — ресурси в {locs} з'явилися",
    '🔴 <b>{p}</b>: перейти на {plan} на сервере {srv} снова нельзя — ресурсы в {where} закончились':
        '🔴 <b>{p}</b>: перейти на {plan} на сервері {srv} знову не можна — ресурси в {where} закінчилися',
    'Нужны ключи API из «💰 Оплаты»: токен Hetzner или ключи OVH — /billing setup':
        'Потрібні ключі API з «💰 Оплати»: токен Hetzner або ключі OVH — /billing setup',
    'Сервер не найден в аккаунте OVH':
        'Сервер не знайдено в акаунті OVH',
    'Сейчас: {t}, {loc}':
        'Зараз: {t}, {loc}',
    '✅ — тариф сейчас есть в датацентре сервера, ❌ — нет в наличии. Нажмите тариф, чтобы следить. Сам тариф бот не меняет — апгрейд делается в панели OVH.':
        '✅ — тариф зараз є в датацентрі сервера, ❌ — немає в наявності. Натисніть тариф, щоб стежити. Сам тариф бот не змінює — апгрейд робиться в панелі OVH.',
    'Список тарифов взят из каталога OVH (у ключа нет права GET /order/*): какие из них OVH действительно предложит для апгрейда, видно в панели.':
        'Список тарифів узято з каталогу OVH (у ключа немає права GET /order/*): які з них OVH справді запропонує для апгрейду, видно в панелі.',
    'нужны ключи OVH (billing.ovh в config.yaml, права GET)':
        'потрібні ключі OVH (billing.ovh у config.yaml, права GET)',
    'Каталог OVH: {c}. Набор датацентров может зависеть от страны каталога.':
        'Каталог OVH: {c}. Набір датацентрів може залежати від країни каталогу.',
    '🌍 Каталог OVH: {c}':
        '🌍 Каталог OVH: {c}',
    '🌍 Каталог какой страны OVH смотреть? Сейчас: {c}. «Авто» — по региону аккаунта.':
        '🌍 Каталог якої країни OVH дивитися? Зараз: {c}. «Авто» — за регіоном акаунта.',
    'Авто':
        'Авто',
    '🔴 Hetzner: сервер {name} не работает, статус {status}':
        '🔴 Hetzner: сервер {name} не працює, статус {status}',
    '📶 Hetzner: сервер {name} израсходовал {pct}% трафика тарифа за месяц ({used} из {incl})':
        '📶 Hetzner: сервер {name} витратив {pct}% трафіку тарифу за місяць ({used} з {incl})',
    '. Дальше исходящий трафик платный':
        '. Далі вихідний трафік платний',
    '✅ Hetzner: сервер {name} снова работает':
        '✅ Hetzner: сервер {name} знову працює',
    "Список изменился — выберите запись заново.":
        "Список змінився — виберіть запис заново.",
    "{onoff} Ночью со звуком":
        "{onoff} Вночі зі звуком",
    "🔔 Уведомления о тарифах будут приходить со звуком и в тихие часы":
        "🔔 Сповіщення про тарифи приходитимуть зі звуком і в тихі години",
    "🔕 В тихие часы уведомления о тарифах — без звука":
        "🔕 У тихі години сповіщення про тарифи — без звуку",
    "💰 Оплата:":
        "💰 Оплата:",
    "Ближайшее списание: {p} {name} — {d} (через {n} дн.), ≈ {a}":
        "Найближче списання: {p} {name} — {d} (через {n} дн.), ≈ {a}",
    "Hetzner {name}: с начала месяца {so_far} из {monthly}":
        "Hetzner {name}: з початку місяця {so_far} з {monthly}",
    "Hetzner: не удалось узнать: {e}":
        "Hetzner: не вдалося дізнатися: {e}",
    "OVH: не удалось узнать: {e}":
        "OVH: не вдалося дізнатися: {e}",
    "📦 Тарифы:":
        "📦 Тарифи:",
    "✅ можно заказать: {items}":
        "✅ можна замовити: {items}",
    "⏳ ждём: {items}":
        "⏳ чекаємо: {items}",
    "💶 {t}: {price} в месяц ({sign}{diff} к нынешнему {cur})":
        "💶 {t}: {price} на місяць ({sign}{diff} до нинішнього {cur})",
    "💶 {t}: {price} в месяц":
        "💶 {t}: {price} на місяць",
    "📸 Снимки Hetzner: {n} шт., {size} ≈ {m} в месяц":
        "📸 Знімки Hetzner: {n} шт., {size} ≈ {m} на місяць",
    "🧾 Итого за все серверы: ≈ {m} в месяц, ≈ {y} в год":
        "🧾 Разом за всі сервери: ≈ {m} на місяць, ≈ {y} на рік",
    "💰 <b>Оплата серверов в месяц</b>":
        "💰 <b>Оплата серверів на місяць</b>",
    "(курс ЕЦБ на {d})":
        "(курс ЄЦБ на {d})",
    "(курс из config.yaml)":
        "(курс з config.yaml)",
    "снимки ({n} шт.)":
        "знімки ({n} шт.)",
    "перезагрузка":
        "перезавантаження",
    "жёсткий сброс (reset)":
        "жорстке скидання (reset)",
    "выключение":
        "вимкнення",
    "выключение питания":
        "вимкнення живлення",
    "включение":
        "увімкнення",
    "переустановка системы (rebuild)":
        "перевстановлення системи (rebuild)",
    "смена тарифа":
        "зміна тарифу",
    "сброс пароля root":
        "скидання пароля root",
    "включён режим rescue":
        "увімкнено режим rescue",
    "выключен режим rescue":
        "вимкнено режим rescue",
    "снимок сервера":
        "знімок сервера",
    "подключён ISO-образ":
        "підключено ISO-образ",
    "отключён ISO-образ":
        "відключено ISO-образ",
    "изменена защита от удаления":
        "змінено захист від видалення",
    "включены бэкапы Hetzner":
        "увімкнено бекапи Hetzner",
    "выключены бэкапы Hetzner":
        "вимкнено бекапи Hetzner",
    "изменена обратная DNS-запись":
        "змінено зворотний DNS-запис",
    "открыта консоль в браузере":
        "відкрито консоль у браузері",
    "☁️ Hetzner: {name} — {what} ({when}). Если это были не вы — смените пароль и токены Hetzner":
        "☁️ Hetzner: {name} — {what} ({when}). Якщо це були не ви — змініть пароль і токени Hetzner",
    " · завершилось ошибкой":
        " · завершилося помилкою",
    "📸 Hetzner: снимку «{desc}» уже {n} дн. ({size}). Снимки платные: если он не нужен, удалите в Cloud Console → Snapshots":
        "📸 Hetzner: знімку «{desc}» вже {n} дн. ({size}). Знімки платні: якщо він не потрібен, видаліть у Cloud Console → Snapshots",
    "🔓 Hetzner: у сервера {name} выключена защита от удаления и переустановки. Включить: Cloud Console → сервер → Protection":
        "🔓 Hetzner: у сервера {name} вимкнено захист від видалення та перевстановлення. Увімкнути: Cloud Console → сервер → Protection",
}

EN = {
    '{v:.1f} ГБ':
        '{v:.1f} GB',
    '{v:.1f} ТБ':
        '{v:.1f} TB',
    'за период {p}':
        'per period {p}',
    'в месяц':
        'per month',
    'в год':
        'per year',
    '💰 <b>Оплата серверов</b>':
        '💰 <b>Server billing</b>',
    'Бот может показывать тариф, цену в месяц и дату следующего списания. Для этого нужны ключи API только на чтение: бот ничего не оплачивает и не меняет.':
        'The bot can show the plan, the monthly price and the next charge date. It needs read-only API keys: the bot pays for nothing and changes nothing.',
    'После правки config.yaml: <code>sudo systemctl restart monitor-bot</code>':
        'After editing config.yaml: <code>sudo systemctl restart monitor-bot</code>',
    '<b>Hetzner</b>: в проекте токена нет серверов':
        "<b>Hetzner</b>: the token's project has no servers",
    'сервер {v}':
        'server {v}',
    'Тариф: {t} ({spec})':
        'Plan: {t} ({spec})',
    'С начала месяца: {v} ({h} ч)':
        'Since the start of the month: {v} ({h} h)',
    'Счёт за месяц Hetzner выставит в начале следующего, ≈ {d}':
        'Hetzner bills the month at the start of the next one, ≈ {d}',
    '<b>OVH</b>: у аккаунта нет VPS':
        '<b>OVH</b>: the account has no VPS',
    'Последний счёт OVH: {d} — {a}':
        'Last OVH invoice: {d}, {a}',
    '❗ Долг OVH: {a}':
        '❗ OVH amount due: {a}',
    '<b>Hetzner</b>: Cloud Console → ваш проект → Security → API tokens → Generate API token, права <b>Read</b>. Токен вписать в config.yaml:':
        '<b>Hetzner</b>: Cloud Console → your project → Security → API tokens → Generate API token, permission <b>Read</b>. Put the token in config.yaml:',
    '<b>OVH</b>: откройте ссылку, войдите в аккаунт OVH, срок (Validity) — Unlimited, права уже заполнены (только GET). Полученные три ключа вписать в config.yaml:':
        '<b>OVH</b>: open the link, sign in to OVH, set Validity to Unlimited; the rights are already filled in (GET only). Put the three keys you get in config.yaml:',
    'Hetzner: цены с НДС по данным API. OVH: цена тарифа из API, последний счёт — с НДС. Обновлено {t}':
        'Hetzner: prices with VAT from the API. OVH: plan price from the API, last invoice with VAT. Updated {t}',
    'API ответил ошибкой HTTP {status}':
        'the API returned HTTP {status}',
    'нет связи с API: {e}':
        'cannot reach the API: {e}',
    'API прислал непонятный ответ':
        'the API sent an unreadable answer',
    'IP {v}':
        'IP {v}',
    'бэкапы {v}':
        'backups {v}',
    'диски {v}':
        'volumes {v}',
    'Цена: {m} в месяц':
        'Price: {m} per month',
    'Трафик наружу: {used} из {incl}':
        'Outgoing traffic: {used} of {incl}',
    'неизвестный endpoint OVH: {e}':
        'unknown OVH endpoint: {e}',
    'Цена: {p} {per}':
        'Price: {p} {per}',
    'Следующее списание: {d} (через {n} дн.)':
        'Next charge: {d} (in {n} days)',
    'Автопродление: ✅ включено':
        'Auto-renewal: ✅ on',
    'Не настроено: {names} — как подключить: /billing setup':
        'Not set up: {names}. How to connect: /billing setup',
    'ключ не принят или у него нет прав (HTTP {status})':
        'the key was rejected or lacks rights (HTTP {status})',
    'Тариф: {t}':
        'Plan: {t}',
    '⚠️ Автопродление выключено: услуга закончится {d}, если не оплатить вручную':
        '⚠️ Auto-renewal is off: the service ends on {d} unless paid manually',
    'создать ключи OVH':
        'create OVH keys',
    '<b>Hetzner</b>: не удалось узнать: {e}':
        '<b>Hetzner</b>: could not fetch: {e}',
    '<b>OVH</b>: не удалось узнать: {e}':
        '<b>OVH</b>: could not fetch: {e}',
    '{n} vCPU':
        '{n} vCPU',
    '{n:g} ГБ RAM':
        '{n:g} GB RAM',
    '{n} ГБ диск':
        '{n} GB disk',
    'Если страница не пускает (так бывает с новыми аккаунтами OVH), подойдёт сервисный аккаунт: вместо трёх ключей <code>client_id</code> и <code>client_secret</code>, как его создать — в README, раздел «Оплата серверов».':
        'If the page will not let you in (this happens with new OVH accounts), use a service account instead: <code>client_id</code> and <code>client_secret</code> instead of the three keys; how to create one is in the README, section "Server billing".',
    'OVH не выдал токен сервисного аккаунта':
        'OVH did not issue a service account token',
    ', оплата раз в год ≈ {a}':
        ', billed once a year ≈ {a}',
    ', оплата раз в {n} мес. ≈ {a}':
        ', billed every {n} months ≈ {a}',
    '⚠️ <b>OVH</b>: через {n} дн. ({d}) закончится оплаченный срок {name}, автопродление выключено — оплатите вручную ≈ {a}':
        '⚠️ <b>OVH</b>: in {n} days ({d}) the paid period of {name} ends and auto-renewal is off. Pay manually ≈ {a}',
    '💰 <b>OVH</b>: через {n} дн. ({d}) спишет ≈ {a} за {name}. Проверьте, что на карте хватает денег.':
        '💰 <b>OVH</b>: in {n} days ({d}) it will charge ≈ {a} for {name}. Check that your card has enough money.',
    'предоплата':
        'prepaid',
    'ваучер':
        'voucher',
    'бонус':
        'bonus',
    'депозит':
        'deposit',
    'счёт OVH':
        'OVH account',
    'Остаток на счёте OVH: {list}':
        'OVH account balance: {list}',
    'Остаток на счёте OVH: 0 — списания идут с привязанного способа оплаты':
        'OVH account balance: 0, charges go to the saved payment method',
    'Остаток на счёте Hetzner API не показывает: счёт списывается со способа оплаты в аккаунте':
        "Hetzner's API has no account balance: invoices are charged to the payment method on the account",
    '✅ Оплачено до {d}':
        '✅ Paid until {d}',
    '❗ Оплаченный срок закончился {d}':
        '❗ The paid period ended on {d}',
    '💰 <b>{p}</b>: через {n} дн. ({d}) спишет ≈ {a} за {name}. Проверьте, что на карте хватает денег.':
        '💰 <b>{p}</b>: in {n} days ({d}) it will charge ≈ {a} for {name}. Check that your card has enough money.',
    '⚠️ <b>{p}</b>: через {n} дн. ({d}) закончится оплаченный срок {name}, автопродление выключено — оплатите вручную ≈ {a}':
        '⚠️ <b>{p}</b>: in {n} days ({d}) the paid period of {name} ends and auto-renewal is off. Pay manually ≈ {a}',
    '{names}: цена и даты из config.yaml (API счетов у них нет)':
        '{names}: price and dates from config.yaml (they have no billing API)',
    '🛒 Заказать {plan}':
        '🛒 Order {plan}',
    '☑️ Несколько тарифов':
        '☑️ Several plans',
    '☑️ Отметьте тарифы — бот напишет, когда станет доступен хоть один. Выбрано: {plans}':
        '☑️ Tick the plans; the bot will notify you when any of them becomes available. Selected: {plans}',
    '⬆️ <b>{p}</b>: сервер {srv} можно перевести на {plans} — ресурсы в {where} появились':
        '⬆️ <b>{p}</b>: server {srv} can be moved to {plans} — resources appeared in {where}',
    '🟢 <b>{p}</b>: можно заказать {plans} — {where}':
        '🟢 <b>{p}</b>: {plans} can be ordered — {where}',
    '✅ {p} {plan} · {where} — есть: {plans}':
        '✅ {p} {plan} · {where} — available: {plans}',
    '☑️ Несколько локаций':
        '☑️ Several locations',
    '☑️ <b>{p} {plan}</b>: отметьте локации, бот напишет, когда тариф появится хоть в одной из них.':
        '☑️ <b>{p} {plan}</b>: tick the locations; the bot will notify you when the plan appears in any of them.',
    'Выбрано: {locs}':
        'Selected: {locs}',
    '👁 Следить за выбранными ({n})':
        '👁 Watch selected ({n})',
    '🛒 {p} {plan}':
        '🛒 {p} {plan}',
    'Тариф {plan} не найден':
        'Plan {plan} not found',
    '⏳ — тариф здесь продаётся, но с Linux сейчас закончился (есть только с Windows).':
        '⏳ — the plan is sold here, but Linux is out of stock right now (Windows only).',
    'Скрыто {n}: там нет ничего — тариф распродан или здесь не продаётся (API OVH это не различает). Сайт OVH такие локации тоже не показывает.':
        'Hidden {n}: nothing there — the plan is sold out or not sold here (the OVH API does not tell them apart). The OVH website hides such locations too.',
    '❌ у OVH — нет ничего: тариф распродан или здесь не продаётся (API это не различает).':
        '❌ at OVH — nothing: sold out or not sold here (the API does not tell them apart).',
    '👁 Показать все локации ({n})':
        '👁 Show all locations ({n})',
    '✅ — можно заказать сейчас, ❌ — нет в наличии.':
        '✅ — can be ordered now, ❌ — out of stock.',
    '🗑 Убрать':
        '🗑 Remove',
    '✏️ Изменить':
        '✏️ Edit',
    '✏️ Какую запись изменить?':
        '✏️ Which entry to edit?',
    '✏️ <b>Запись {n}</b>':
        '✏️ <b>Entry {n}</b>',
    '📋 Изменить тарифы':
        '📋 Change plans',
    '📍 Изменить локации':
        '📍 Change locations',
    '🔼 Выше':
        '🔼 Up',
    '🔽 Ниже':
        '🔽 Down',
    '💾 Сохранить ({n})':
        '💾 Save ({n})',
    'Сервер {srv} не найден — запись можно только убрать':
        'Server {srv} not found — the entry can only be removed',
    '✏️ Запись {n} изменена':
        '✏️ Entry {n} updated',
    '🔄 Проверить сейчас':
        '🔄 Check now',
    '⚠️ {e}':
        '⚠️ {e}',
    '🌍 Любая локация':
        '🌍 Any location',
    'Этот тариф уже в списке':
        'This plan is already on the list',
    'В каталоге OVH не нашлось тарифов VPS':
        'No VPS plans found in the OVH catalog',
    'В списке уже {n} тарифов — сначала уберите лишние':
        'The list already has {n} plans — remove some first',
    '👁 Добавлено: {p} {plan} · {where}':
        '👁 Added: {p} {plan} · {where}',
    '🗑 Убрано: {p} {plan} · {where}':
        '🗑 Removed: {p} {plan} · {where}',
    'Фалькенштайн':
        'Falkenstein',
    'Нюрнберг':
        'Nuremberg',
    'Хельсинки':
        'Helsinki',
    'Эшберн':
        'Ashburn',
    'Хиллсборо':
        'Hillsboro',
    'Сингапур':
        'Singapore',
    'Гравлин':
        'Gravelines',
    'Страсбург':
        'Strasbourg',
    'Рубе':
        'Roubaix',
    'Монреаль':
        'Montreal',
    'Варшава':
        'Warsaw',
    'Лондон':
        'London',
    'Франкфурт':
        'Frankfurt',
    'Сидней':
        'Sydney',
    'Милан':
        'Milan',
    'Мумбаи':
        'Mumbai',
    'Торонто':
        'Toronto',
    'Вирджиния':
        'Virginia',
    'Орегон':
        'Oregon',
    '❌ {p} {plan} · {where} — нет в наличии':
        '❌ {p} {plan} · {where} — out of stock',
    'любая локация':
        'any location',
    '❔ {p} {plan} · {where} — нет в каталоге':
        '❔ {p} {plan} · {where} — not in the catalog',
    '⚪ {p} {plan} · {where} — не удалось проверить':
        '⚪ {p} {plan} · {where} — could not check',
    '✅ {p} {plan} · {where} — можно заказать':
        '✅ {p} {plan} · {where} — can be ordered',
    '📦 <b>Наличие тарифов</b>':
        '📦 <b>Plan availability</b>',
    'Бот проверяет список раз в {n} мин и пишет, когда тариф появился или закончился.':
        'The bot checks the list every {n} min and tells you when a plan becomes available or sells out.',
    'Сейчас: {t} ({c} vCPU, {m:g} ГБ RAM, {d} ГБ диск), {loc}':
        'Now: {t} ({c} vCPU, {m:g} GB RAM, {d} GB disk), {loc}',
    '✅ {p} {plan} · есть: {locs}':
        '✅ {p} {plan} · available: {locs}',
    'Проверено {t}. У Contabo API наличия нет.':
        'Checked {t}. Contabo has no availability API.',
    'Больших тарифов в этой локации нет.':
        'No bigger plans in this location.',
    '{mark} {t} — {c} vCPU, {m:g} ГБ RAM, {d} ГБ диск, {price} в месяц':
        '{mark} {t} — {c} vCPU, {m:g} GB RAM, {d} GB disk, {price} per month',
    'нужен токен Hetzner (billing.hetzner_token в config.yaml, права Read)':
        'a Hetzner token is needed (billing.hetzner_token in config.yaml, Read rights)',
    '🟢 <b>{p}</b>: тариф {plan} можно заказать — {locs}':
        '🟢 <b>{p}</b>: plan {plan} can be ordered — {locs}',
    '🔴 <b>{p}</b>: тариф {plan} пропал из каталога':
        '🔴 <b>{p}</b>: plan {plan} disappeared from the catalog',
    '🔴 <b>{p}</b>: тариф {plan} закончился ({where})':
        '🔴 <b>{p}</b>: plan {plan} sold out ({where})',
    '🆕 Новый сервер':
        '🆕 New server',
    '⬆️ Апгрейд текущего':
        '⬆️ Upgrade current',
    '👁 Слежу за апгрейдом: {srv} → {plan}':
        '👁 Watching the upgrade: {srv} → {plan}',
    '⬆️ Апгрейд какого сервера?':
        '⬆️ Upgrade which server?',
    '🆕 <b>{p} {plan}</b> для нового сервера: в какой локации ждать?':
        '🆕 <b>{p} {plan}</b> for a new server: which location to wait for?',
    '🆕 <b>Новый сервер</b>: какой хостинг? У Contabo API наличия нет.':
        '🆕 <b>New server</b>: which host? Contabo has no availability API.',
    '🆕 <b>Hetzner</b>: какой тариф для нового сервера?':
        '🆕 <b>Hetzner</b>: which plan for the new server?',
    '🆕 <b>OVH</b>: какой тариф для нового сервера?':
        '🆕 <b>OVH</b>: which plan for the new server?',
    'Сервер не найден в проекте Hetzner':
        'Server not found in the Hetzner project',
    '🆕 <b>Для нового сервера</b> — тариф можно заказать в локации:':
        '🆕 <b>For a new server</b> — the plan can be ordered in the location:',
    '⬆️ <b>Апгрейд текущего сервера</b> — можно перейти на тариф, не меняя локацию:':
        '⬆️ <b>Upgrade of the current server</b> — can switch to the plan without changing location:',
    '⬆️ <b>Апгрейд текущего сервера · {name}</b>':
        '⬆️ <b>Upgrade current server · {name}</b>',
    '✅ — можно перейти сейчас, ❌ — в этой локации нет ресурсов. Нажмите тариф, чтобы следить: бот напишет, когда на него можно будет перейти. Сам тариф бот не меняет — переход делается в Hetzner Console (Rescale).':
        '✅ — you can switch now, ❌ — no capacity in this location. Tap a plan to watch it: the bot will tell you when you can switch. The bot never changes the plan itself — switching is done in Hetzner Console (Rescale).',
    'пока ничего — кнопка «🆕 Новый сервер»':
        'nothing yet — the «🆕 New server» button',
    'пока ничего — кнопка «⬆️ Апгрейд текущего»':
        'nothing yet — the «⬆️ Upgrade current» button',
    '⬆️ <b>{p}</b>: сервер {srv} можно перевести на тариф {plan} — ресурсы в {locs} появились':
        '⬆️ <b>{p}</b>: server {srv} can be switched to plan {plan} — capacity in {locs} is back',
    '🔴 <b>{p}</b>: перейти на {plan} на сервере {srv} снова нельзя — ресурсы в {where} закончились':
        '🔴 <b>{p}</b>: server {srv} can no longer switch to {plan} — capacity in {where} ran out',
    'Нужны ключи API из «💰 Оплаты»: токен Hetzner или ключи OVH — /billing setup':
        'API keys from «💰 Billing» are needed: a Hetzner token or OVH keys — /billing setup',
    'Сервер не найден в аккаунте OVH':
        'Server not found in the OVH account',
    'Сейчас: {t}, {loc}':
        'Now: {t}, {loc}',
    '✅ — тариф сейчас есть в датацентре сервера, ❌ — нет в наличии. Нажмите тариф, чтобы следить. Сам тариф бот не меняет — апгрейд делается в панели OVH.':
        "✅ — the plan is in stock in the server's datacenter, ❌ — out of stock. Tap a plan to watch it. The bot never changes the plan itself — the upgrade is done in the OVH panel.",
    'Список тарифов взят из каталога OVH (у ключа нет права GET /order/*): какие из них OVH действительно предложит для апгрейда, видно в панели.':
        'The plan list comes from the OVH catalog (the key has no GET /order/* right): which of them OVH actually offers as an upgrade is shown in the panel.',
    'нужны ключи OVH (billing.ovh в config.yaml, права GET)':
        'OVH keys are needed (billing.ovh in config.yaml, GET rights)',
    'Каталог OVH: {c}. Набор датацентров может зависеть от страны каталога.':
        'OVH catalog: {c}. The set of datacenters may depend on the catalog country.',
    '🌍 Каталог OVH: {c}':
        '🌍 OVH catalog: {c}',
    '🌍 Каталог какой страны OVH смотреть? Сейчас: {c}. «Авто» — по региону аккаунта.':
        '🌍 Which country\'s OVH catalog to use? Now: {c}. "Auto" follows the account region.',
    'Авто':
        'Auto',
    '🔴 Hetzner: сервер {name} не работает, статус {status}':
        '🔴 Hetzner: server {name} is down, status {status}',
    '📶 Hetzner: сервер {name} израсходовал {pct}% трафика тарифа за месяц ({used} из {incl})':
        "📶 Hetzner: server {name} has used {pct}% of the plan's monthly traffic ({used} of {incl})",
    '. Дальше исходящий трафик платный':
        '. Further outgoing traffic is billed',
    '✅ Hetzner: сервер {name} снова работает':
        '✅ Hetzner: server {name} is running again',
    "Список изменился — выберите запись заново.":
        "The list has changed — pick the entry again.",
    "{onoff} Ночью со звуком":
        "{onoff} Sound at night",
    "🔔 Уведомления о тарифах будут приходить со звуком и в тихие часы":
        "🔔 Plan notifications will make a sound during quiet hours too",
    "🔕 В тихие часы уведомления о тарифах — без звука":
        "🔕 During quiet hours plan notifications are silent",
    "💰 Оплата:":
        "💰 Billing:",
    "Ближайшее списание: {p} {name} — {d} (через {n} дн.), ≈ {a}":
        "Next charge: {p} {name} — {d} (in {n} days), ≈ {a}",
    "Hetzner {name}: с начала месяца {so_far} из {monthly}":
        "Hetzner {name}: {so_far} of {monthly} this month",
    "Hetzner: не удалось узнать: {e}":
        "Hetzner: could not fetch: {e}",
    "OVH: не удалось узнать: {e}":
        "OVH: could not fetch: {e}",
    "📦 Тарифы:":
        "📦 Plans:",
    "✅ можно заказать: {items}":
        "✅ can be ordered: {items}",
    "⏳ ждём: {items}":
        "⏳ waiting: {items}",
    "💶 {t}: {price} в месяц ({sign}{diff} к нынешнему {cur})":
        "💶 {t}: {price} per month ({sign}{diff} vs current {cur})",
    "💶 {t}: {price} в месяц":
        "💶 {t}: {price} per month",
    "📸 Снимки Hetzner: {n} шт., {size} ≈ {m} в месяц":
        "📸 Hetzner snapshots: {n}, {size} ≈ {m} per month",
    "🧾 Итого за все серверы: ≈ {m} в месяц, ≈ {y} в год":
        "🧾 Total for all servers: ≈ {m} per month, ≈ {y} per year",
    "💰 <b>Оплата серверов в месяц</b>":
        "💰 <b>Server costs per month</b>",
    "(курс ЕЦБ на {d})":
        "(ECB rate of {d})",
    "(курс из config.yaml)":
        "(rate from config.yaml)",
    "снимки ({n} шт.)":
        "snapshots ({n})",
    "перезагрузка":
        "reboot",
    "жёсткий сброс (reset)":
        "hard reset",
    "выключение":
        "shutdown",
    "выключение питания":
        "power off",
    "включение":
        "power on",
    "переустановка системы (rebuild)":
        "system reinstall (rebuild)",
    "смена тарифа":
        "plan change",
    "сброс пароля root":
        "root password reset",
    "включён режим rescue":
        "rescue mode enabled",
    "выключен режим rescue":
        "rescue mode disabled",
    "снимок сервера":
        "server snapshot",
    "подключён ISO-образ":
        "ISO image attached",
    "отключён ISO-образ":
        "ISO image detached",
    "изменена защита от удаления":
        "delete protection changed",
    "включены бэкапы Hetzner":
        "Hetzner backups enabled",
    "выключены бэкапы Hetzner":
        "Hetzner backups disabled",
    "изменена обратная DNS-запись":
        "reverse DNS record changed",
    "открыта консоль в браузере":
        "web console opened",
    "☁️ Hetzner: {name} — {what} ({when}). Если это были не вы — смените пароль и токены Hetzner":
        "☁️ Hetzner: {name} — {what} ({when}). If this was not you, change your Hetzner password and tokens",
    " · завершилось ошибкой":
        " · failed",
    "📸 Hetzner: снимку «{desc}» уже {n} дн. ({size}). Снимки платные: если он не нужен, удалите в Cloud Console → Snapshots":
        "📸 Hetzner: snapshot «{desc}» is {n} days old ({size}). Snapshots are paid: if you don't need it, delete it in Cloud Console → Snapshots",
    "🔓 Hetzner: у сервера {name} выключена защита от удаления и переустановки. Включить: Cloud Console → сервер → Protection":
        "🔓 Hetzner: delete and rebuild protection is off for server {name}. Turn it on: Cloud Console → server → Protection",
}
