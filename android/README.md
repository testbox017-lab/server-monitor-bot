# Приложение «Монитор» для Android

Показывает то же, что бот в Telegram: сводку серверов, карточки, графики, алерты, журнал инцидентов, отчёт.
Данные берёт из API бота (`api.py`, только чтение) через сеть Tailscale. Нужен Android 12 или новее.

## Подключение

1. На сервере включено API (секция `api:` в `config.yaml`, см. README бота, «Приложение для телефона»).
2. На телефоне стоит Tailscale и вход в тот же аккаунт, что у сервера.
3. В Telegram: `/app add Телефон` — бот пришлёт QR-код. Отсканируйте его в приложении («📷 Сканировать QR-код»)
   или обычной камерой телефона — ссылка `monitorbot://connect…` откроет приложение.

Для действий (♻️ перезапуск, ⬆️ обновление образа, 🧹 очистка, 🚫 бан IP, 🔄 перезагрузка — в карточке сервера,
раздел «🧰 Действия») подключайте телефон командой `/app full Телефон`. Каждое действие подтверждается в приложении,
начало и итог приходят и в Telegram.

Токен хранится на телефоне зашифрованным (Android Keystore) и не попадает в резервные копии. Отключить:
«Ещё → Отключить телефон», а на сервере — `/app revoke Телефон`.

## Сборка

Собирает GitHub Actions (`.github/workflows/android.yml`):
- на каждый PR с изменениями в `android/` и на push в `main` — тесты и debug-APK (артефакт `monitor-debug-apk`
  на странице запуска, хранится 14 дней). Debug-APK каждой сборки подписан своим ключом: следующую сборку
  можно поставить только после удаления прежней;
- на тег `app-vX.Y.Z` — release-APK (сжат R8, в несколько раз меньше debug), подписанный вашим ключом, в GitHub Releases. Такие версии ставятся поверх
  прежних: «Ещё → 🔄 Проверить обновления» сам скачает новый APK с GitHub и откроет установщик Android
  (один раз попросит разрешить приложению установку приложений).

### Ключ подписи (один раз)

Ключ создаёте вы, в репозиторий и в чат он не попадает. Нужен `keytool` из любого JDK 17+
(например, Temurin). В PowerShell:

```powershell
keytool -genkeypair -v -keystore monitor-release.jks -alias monitor -keyalg RSA -keysize 4096 -validity 36500
[Convert]::ToBase64String([IO.File]::ReadAllBytes("monitor-release.jks")) | Set-Clipboard
```

В GitHub: Settings → Secrets and variables → Actions → New repository secret:
`ANDROID_KEYSTORE_BASE64` (из буфера обмена), `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS` (`monitor`),
`ANDROID_KEY_PASSWORD`. Файл `monitor-release.jks` сохраните в надёжном месте: без него обновления не встанут
поверх установленной версии.

**Выпуск сам:** после мержа в `main`, где менялась папка `android/`, сборка берёт следующий номер (последний тег
`app-vX.Y.Z` → `Z+1`), создаёт тег и выпуск и прикладывает APK — через 5–7 минут «🔄 Проверить обновления» в приложении
его увидит. Номер с новым X или Y (например `app-v0.4.0`) — вручную, как ниже.

Выпуск вручную: `git tag app-v0.1.0 && git push origin app-v0.1.0` — или на GitHub: Releases → Draft a new release →
Choose a tag → ввести `app-v0.1.0` (Create new tag, ветка main) → Publish release. Сборка сама добавит APK
`monitor-0.1.0.apk` к этому выпуску через 5–7 минут.

## Локально

Android Studio → Open → папка `android/`. Или `./gradlew assembleDebug` (нужен Android SDK).
