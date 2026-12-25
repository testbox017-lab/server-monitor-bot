# Server Monitor Bot

[Русский](README.md) · **English**

A self-hosted Telegram bot that watches a Linux or Windows server: CPU, RAM, swap, disks, temperature, services, processes and Docker containers. It answers commands, sends an alert when a threshold is crossed or something goes down, and a second message when everything has recovered. On top of monitoring it does SSH security alerts, IP blocking, backup checks, package updates and one-tap admin actions, all from the chat.

Python 3, python-telegram-bot 22, psutil, SQLite, matplotlib. Interface in Russian, Ukrainian or English.

## Controls

A persistent keyboard at the bottom of the chat: **🖥 Servers**, **Alerts**, **📣 Hosting**, **Report**, **Billing**, **📦 Plans**, **⬆️ Updates**, **Settings**. "🖥 Servers" shows one line per server (CPU, RAM, disk, alerts, traffic in/out for the day and the month) and a button for each; every server card has the same buttons: Refresh, Chart, Processes, Services and logs, Network and disk, Updates, Actions, Blocked IPs, All servers. Inline buttons under messages: "Refresh" (updates the message in place), sort processes by CPU/RAM, "Mute for 1 h" and "Until morning" under an alert.

The **Settings** menu (saved to `settings.json`, previous version in `settings.json.bak`):
- CPU / RAM / disk thresholds (±5%) and how long a breach must last (1 / 5 / 15 min);
- check interval (30 s / 1 min / 5 min);
- what to watch: toggle services and containers, "➕" lists the ones running on the server;
- quiet hours: at night only critical alerts (a service, container or process went down);
- reminders about an unresolved problem (30 / 60 / 180 min);
- daily summary at 09:00 or 20:00;
- reset to the values from `config.yaml` (asks first; connected phones and PCs, “📦 Plans”, server names and the autoban whitelist are kept).

**🌐 Sites and ports** in settings and `/probe`: external checks. `/probe https://example.com` adds a website, `/probe https://example.com/health | OK` also looks for text on the page, `/probe tcp://host:5432` checks a port, `ping://host` and `dns://name` do ping and DNS. Results show up under "Services".

**🐳 Docker** in settings: watch all containers automatically, alert on errors in container logs.

Commands: `/status`, `/procs`, `/mem`, `/services`, `/alerts`, `/incidents`, `/report`, `/billing`, `/stock`, `/settings`, `/logs name [lines]`, `/chart 1h|24h|7d`, `/probe address`, `/backup`, `/net`, `/speed`, `/clean`, `/updates`, `/ban IP`, `/mute 2h`, `/unmute`, `/maint 45m`, `/actions`, `/lang`.

## Language

Russian (default), Ukrainian or English: **Settings → 🌐 Язык · Мова · Language** or `/lang uk|en|ru`. Buttons, replies, alerts, summaries, the weekly report and chart labels follow the chosen language. The default is `lang:` in `config.yaml`.

For developers: strings in the code are written in Russian and wrapped in `_()` (`_("Диск {path}", path=p)`); translations live in `loc_*.py`, one file per part of the bot (`locales.py` merges them). `tests/test_i18n.py` fails if a string is missing `_()` or a translation.

## History and charts

Once a minute the bot writes CPU, RAM, disk usage and network counters to `metrics.db` (SQLite, 30 days, about 10 MB). The "📈 Chart" button sends an image for 1 h / 24 h / 7 days with peaks and traffic. The daily summary has the day's peaks, disk growth, traffic and a forecast like "at the current rate the disk fills up in N days".

## Alerts

- Resources (CPU, RAM, disk, temperature): when the breach lasts longer than the configured time.
- Services, Docker containers, processes: immediately.
- Server reboot, OOM killer, "reboot required after updates".
- Any systemd unit in the failed state, even if it is not in `services` (cloud-init is ignored, see
  `failed_units_ignore`). Clock not synchronized via NTP for over 30 minutes; the second server's clock
  differs from the main one by more than 2 minutes.
- Docker: container stopped or restarted (including Docker's own auto-restart), healthcheck `unhealthy`, errors in logs (`Traceback`, `ERROR`, `CRITICAL`, `Exception`, `FATAL`, at most once per 15 min). Per-container CPU and RAM in "Status", a "📜 Logs" button under the alert.
- External checks: a site, port, ping or DNS fails 2 checks in a row (also sent during quiet hours). TLS certificates of https sites: warnings 14, 7, 3 and 1 day before expiry and on the day.
- Unusual load: CPU or RAM far above what is normal for this hour for 15 minutes (baseline from 14 days of history, at least 3 days needed), even when far below the threshold.
- Memory growth: RAM grows steadily for 6 hours and would run out in under 12 hours at that rate (looks like a leak). The alert names the process using the most memory.
- Under an alert: "✔️ Acknowledge" (no reminders until the problem clears), "💤 This one for 1 h", "🔕 All for 1 h". More than 3 alerts in one check arrive as a single message with "Acknowledge all".
- When a problem clears, a "Recovered" message; until then, reminders.
- **Quiet hours** (23:00–06:00, 23:00–08:00, 00:00–07:00, 22:00–09:00): only critical alerts at night.
- **Maintenance** (30 min, 1 h, 2 h, or `/maint 45m`, `/maint off`): no alerts at all while you work on the server. Problems are still logged, marked "maintenance", and not counted as downtime in the weekly report.
- Alert state is kept in `state.json`, so a restart does not repeat old alerts.

## Incident log and weekly report

- `/incidents`: the last 15 incidents with start time and duration, and downtime over 7 days. Incidents are always logged, even during quiet hours or when notifications are muted. Stored in `metrics.db` for 180 days.
- **Weekly report** every Monday at 09:00: incidents and downtime by problem compared with last week, uptime of each external check, average and peak load, disk, traffic, events by type, backups, number of IPs blocked by the bot, and a 7-day chart.

## Server health report

The **📋 Report** button at the bottom of the chat, or `/report` in the command menu. Periods: last 24 hours, last week, last month, yesterday, or any date from the calendar ("📅 For a date…"); also `/report 25.11`, `/report 2026-11-25`, `/report week`. **Daily on a schedule:** "📋 Report → ⏰ Send every day…" (or "Settings → 📋 Summaries and report"): 08:00, 09:00, 20:00, or your own time: press "✏️ Custom time" and send it as a message (`07:45`), or use `/report time 07:45`; turn it off with `/report time off`. The time follows the `tz` time zone (Kyiv by default). If the time falls within quiet hours, the report arrives silently. In `config.yaml` this is `daily_report: "08:30"`. **Monthly report on the 1st:** at 09:00 (`monthly_report`, change it in "Settings → 📋 Summaries", `null` = off) you get a report for the previous calendar month for all servers, plus a message with the monthly price of each server and the total in one currency. Send it now: the "Last month" button in "📋 Report" or `/report pm`. **🧾 Daily bot error digest**: every day at 09:00 (`error_digest`, `null` = off) — for each container and service on all servers, how many error lines there were and the 5 most frequent ones (lines that differ only in time, numbers and ids count as one). Errors that did not trigger an alert (night, `/mute`, at most once per 15 minutes) are counted too. No errors, no message. It is followed by **📐 capacity headroom**: CPU and RAM per server over 30 days ("usually up to" is the 95th percentile, plus peak and average) and a verdict: "⬆️ consider an upgrade" (above `capacity_high`, 80%), "✅ enough headroom" or "⬇️ plenty of headroom" (below `capacity_low`, 25%). Short spikes do not count. `capacity_advice: false` = off. You get one message per server (this one and every server in `remote_servers`): uptime and reboots; CPU, load average, RAM (average and peak with time), disk, traffic; incidents and downtime, failed systemd units; containers with failure restarts, deploys, log errors and network errors; SSH logins, failed attempts, autoban and fail2ban, IPs blocked now; clock (NTP), package updates and reboot needed, backup and PC copy freshness; and a short "👀 Needs attention" list.

For past dates the bot saves a state snapshot every hour (services, containers, updates, backups, bans, clock, failed login counter) and daily metric totals in `metrics.db`: every snapshot for 14 days, then one per day, 400 days in total. Per-minute metrics are kept for 32 days. A report for a date before this version was installed only has metrics and the incident log.

## Server billing
The **💰 Billing** button at the bottom of the chat (also under "Status") or `/billing`. For each server the bot shows the plan, the monthly price and the next charge:
- **Hetzner** (Hetzner Cloud API): plan, location, monthly price with VAT (server, IPv4, backups, volumes), the amount so far this month at the hourly price (capped at the monthly price), outgoing traffic out of the included amount. The Cloud API has no invoices: Hetzner bills a month at the start of the next one.
- **OVH** (OVH API): VPS plan, price, next charge date and days left, whether auto-renewal is on (a warning if it is off), the last invoice with VAT, the OVH account balance (prepaid, vouchers, bonuses) and any amount due. Hetzner's API has no balance. If the VPS is paid a year ahead, the monthly price is followed by "billed once a year ≈ amount".
- **Contabo and other providers without a billing API**: put the plan, price, term and payment date into `config.yaml` (`billing.manual`, example below). The bot works out when the paid term ends and when the next charge is (with auto-renewal it moves on to the next term by itself). After a new payment, update `paid`.
- **Hetzner snapshots**: how many, how many GB and their monthly cost.
- **🧾 Total for all servers**: monthly and yearly cost in one currency (`billing.currency`, EUR by default) at the ECB rate (refreshed every 12 h). The "💱 Total in …" button switches the currency (EUR → USD → GBP). Your own rate per 1 EUR: `billing.rates: {USD: 1.05}`. Without a rate, amounts in another currency are added separately ("6.49 € + 17.14 $"). Prices are approximate: Hetzner with VAT, OVH the plan price from the API.
- **Charge reminder (OVH and manual entries)**: at 10:00, 7 days and 1 day before the charge date, the bot says how much will be charged (or, with auto-renewal off, that you need to pay manually). Days: `billing_remind_days: [7, 1]`; `[]` turns it off.

The keys are **read-only**: the bot pays for nothing and changes nothing. `/billing setup` shows the steps.
- Hetzner: Cloud Console → project → Security → API tokens → Generate API token, permission **Read**.
- OVH: open `https://api.eu.ovhcloud.com/createToken/?GET=/me&GET=/me/*&GET=/vps&GET=/vps/*&GET=/services/%2A`, sign in, Validity: Unlimited. The rights are pre-filled (GET only). The page gives you the Application key, Application secret and Consumer key.
- The OVH region follows your control panel address: `ca.ovhcloud.com` (Canada/world) → `endpoint: ovh-ca`, and use `ca` instead of `eu` in every link (`https://ca.api.ovh.com/createToken/…`, console `https://ca.api.ovh.com/console/`); `ovh.com`/`eu.ovhcloud.com` → `ovh-eu`. A sign-in on another region's page fails ("right site for your region").
- OVH, if that page rejects your email and password (happens with new accounts): a **service account**.
  1. Open the API console `https://eu.api.ovh.com/console/` (same sign-in as the control panel), find `POST /me/api/oauth2/client` and run it with `{"callbackUrls": [], "flow": "CLIENT_CREDENTIALS", "name": "monitor-bot", "description": "billing read-only"}`. The answer has `clientId` and `clientSecret` (the secret is shown once, save it).
  2. OVH control panel → Identity and Access Management → Policies → Create a policy: identity is the `monitor-bot` service account; product types VPS and Account (your VPS and your account); actions: **read only**.
  3. In `config.yaml`, use `client_id` and `client_secret` instead of the three keys.

```yaml
billing:
  hetzner_token: "…"          # Hetzner Cloud project token with Read permission
  ovh:
    endpoint: ovh-eu          # ovh-eu, ovh-ca or ovh-us
    app_key: "…"
    app_secret: "…"
    consumer_key: "…"
    # or a service account instead of the three keys above:
    # client_id: "…"
    # client_secret: "…"
  manual:                     # no API: data from the provider's panel
    - name: contabo
      provider: Contabo
      plan: "Cloud VPS 6"
      price: 8.64             # per month
      currency: USD
      period: 24              # months per payment
      paid: 2026-12-03        # date of the last payment
      auto: true              # charged to the card automatically
```
Restart the bot after editing `config.yaml`. API answers are kept for 30 minutes; "🔄 Refresh" asks again. You can connect just one of the providers.

## Plan availability
The **📦 Plans** button at the bottom of the chat or `/stock`. The list has two parts:

- **🆕 New server**: a plan and location where you want to order a new server, e.g. "Hetzner CX33 · FSN1" or
  "OVH VPS-2 · any location", added with buttons: host → plan → location (each location shows ✅ can be ordered /
  ❌ out of stock). The bot sends "🟢 can be ordered" and "🔴 sold out".
- **⬆️ Upgrade current**: pick a server (Hetzner or OVH), then see bigger plans in its location with availability.
  Hetzner: same architecture, more cores or memory, disk not smaller, with price. OVH: plans from
  `/order/upgrade/vps/{name}` if the key has `GET /order/*`, otherwise from the catalog (same generation, higher
  model); availability in the VPS datacenter. A tapped plan goes on the list and the bot sends "⬆️ server can be
  switched to …" when capacity appears. The bot never changes the plan; switching is done in Hetzner Console
  (Rescale) or the OVH panel.

**✏️ Edit** lets you pick an entry and change its locations (new server) or plans (upgrade), move it up/down
within its section, or remove it.

The list is checked every 5 minutes (`stock_interval_min`, at least 5). "Sold out" is sent only after the plan is missing on two checks in a row, so a brief API glitch does not cause 🔴 followed by 🟢 again. Silent at night, with `/mute` and in maintenance.

- **Hetzner**: Cloud API (`/server_types`, `locations[].available`), the same read-only token as for billing.
- **OVH**: the public order API (`/vps/order/rule/datacenter`, `linuxStatus`), no keys needed. The catalog country
  follows `billing.ovh.endpoint` (CA for `ovh-ca`); pick another with the "🌍 OVH catalog" button when choosing an OVH plan (or `stock_ovh_subsidiary: GB`).
- **Contabo** has no availability API.


## Hetzner Cloud alerts
With the same read-only token as Billing (`billing.hetzner_token`), every 5 minutes (`hetzner_alerts_interval_min`) the bot
asks the Hetzner Cloud API about the project's servers and reports:
- **🔴 server is down** — status is not `running` for two polls in a row (a short reboot stays quiet), and **✅ running again**.
  The bot cannot see its own server switched off (it runs there) — use `heartbeat_url` for that;
- **📶 plan traffic** — outgoing traffic this month passed 80% and 100% of the included amount (`hetzner_traffic_pct`, `[]` = off);
- **🔓 protection off** — the server's delete and rebuild protection is off (Cloud Console → server → Protection). Said once, until you turn it on (`hetzner_protection_alert: false` = off);
- **☁️ server actions** — reboot, shutdown, rebuild, rescue, password reset, plan change, snapshot and more, done in Cloud Console or via the API. The bot itself does nothing through the API, so every such action is yours or someone else's. Rebuild, rescue, password reset, ISO, protection change and web console arrive with sound, even at night (that is what an account takeover looks like). Old actions are not sent on the first run (`hetzner_actions_alert: false` = off);
- **📸 old snapshot** — a snapshot older than 30 days (`hetzner_snapshot_days`, `0` = off): snapshots are paid, one reminder per snapshot.

Servers switched off on purpose go to `hetzner_alerts_ignore: [name]`. Turn it all off with `hetzner_alerts: false`.

## Automatic updates and "bot went silent"

- **🩹 Automatic updates** (unattended-upgrades) — hourly on every server: off (⚠️), not run for more than 3 days (`autoupd_max_days`), or the last run ended with an error (❌). Said once, until the problem is gone. The weekly report has a line per server: last run and how many packages were installed. `autoupd_alerts: false` = off. Needs the helper with the `uu-status` command and agent v13.
- **🔇 Bot went silent** — a container or service is running but has written nothing to its log for longer than set (it probably hangs). Turned on per bot in `config.yaml`: `silence_alerts: {bankinfo_bot-bot-1: 6, "ovh:weather-bot": 12}` — name → hours of silence, `server:name` for another server. Many bots are quiet when nobody uses them, so pick hours with a margin. When lines appear again: "🔊 writing to the log again". Needs the helper with `last-log` and agent v13.
- **🗂 Backup scripts** — the bot reads status files written by other scripts (the BankInfo backup and its weekly restore test into a temporary database) listed in `/etc/monitor-bot/status-watch` (example: `deploy/status-watch`): an error in the line ("НЕ УДАЛАСЬ", ERROR…) or a file not updated for too long raises an alert, checked hourly. The result is in the weekly report. `status_files_alerts: false` = off. Needs the helper with the `status-files` command.

## Hosting status news
The bot reads status page feeds (RSS/Atom) and sends new entries about outages and planned maintenance, and the latest update when an entry changes. Every 15 minutes (`status_feed_interval_min`); silent during quiet hours, `/mute` and maintenance. Old entries are not sent on the first poll.
The **📣 Hosting** button (or `/hosting`) shows the last 3 entries of each feed, filtered, with date and link.
With no matching entries it says "✅ No outages or maintenance for your servers"; set your own wording with `scope` (for example `scope: Your VPS (London)`).
`match` filter: whole words, case-insensitive; a list of words means any of them, a list of groups means at least one word from each group (for example "VPS" and "UK2"). An unreachable status page is not an alert, only a log line.

```yaml
status_feeds:
  - name: Contabo
    url: https://contabo-status.com/rss
  - name: Hetzner
    url: https://status.hetzner.com/en.atom
    match: [HEL1, Cloud, General]
  - name: OVH
    url: https://public-cloud.status-ovhcloud.com/history.atom
    match: [[VPS, Virtual Private Server], [UK, UK2, Global]]
```

## Other servers

One bot can watch other servers too: on every check it logs in over SSH and asks the agent `deploy/monitor-agent`
for CPU, memory, disks, services, containers and pending reboot. Thresholds are shared with the main server.
Alerts carry the other server's name in the header; `/servers` shows its last state. Two failed polls in a row
raise a critical "📡 Server is not responding" alert. The agent is read-only and is reached with a key restricted
in `/root/.ssh/authorized_keys` by `command="/usr/local/sbin/monitor-agent",restrict`. See `remote_servers` in
`config.example.yaml` and the Russian README for step-by-step setup.

With other servers configured, "🧰 Actions" and `/actions` first ask which server. Commands take a server name:
`/status ovh`, `/procs ovh`, `/mem ovh`, `/services ovh`, `/logs ovh [name [lines]]`, `/chart 7d ovh`, `/net ovh`,
`/updates ovh`, `/actions ovh`, `/ban IP ovh` (fail2ban on that server). Without a name they act on the main server.

## Security

- SSH login from a new IP: immediately. Password brute force (more than the threshold of failed attempts in 10 minutes): at most once an hour. The bot needs to read the sshd journal: `sudo usermod -aG systemd-journal monitor`.
- A new port open to the outside (not localhost). Ports open on first start are remembered as normal. Server cards group ports into open to the internet (listening on an external address; the firewall is not taken into account), Tailscale only, and system (DHCP and Tailscale itself, no alerts for new ones). Other servers need agent v18; with an older one ports are shown in a single line.
- A container port published to the outside (not on 127.0.0.1): Docker bypasses ufw, so neither ufw rules nor IP bans close it. The bot reports each such port once (including ones already open), suggesting to publish it on 127.0.0.1. Turn off with `docker_port_alerts: false`.
- Server access changed: an SSH key added to or removed from `authorized_keys` (fingerprint and comment only, the bot never sees the keys), a new user who can log in, another uid 0, someone added to the sudo/admin/wheel/docker groups, a sudoers file changed. Sent during quiet hours too. The first snapshot is remembered as normal. The main server is checked every `access_check_min` minutes with the helper command `access-audit`, the other server with every agent reply. Turn off with `access_alerts: false`.
- Ubuntu security updates: checked every 6 hours, reminder at most once a day.
- **If the whole server goes down, the bot can't tell you**, so there is `heartbeat_url`: the bot pings an external service (for example healthchecks.io) on every check, and that service notifies you when the pings stop.

All of this is toggled in **Settings → 🛡 Security**.

## Network and disk

"🌐 Network and disk" or `/net`: receive/send rate per interface, traffic per day and week, top remote IPs by connection count, processes doing the most disk I/O, inode usage (alert above `thresholds.inode`, 90% by default).

"🚀 Speed test" in a server card or `/speed` (`/speed ovh` for another server) first asks for a target:
Cloudflare (`speed.cloudflare.com`: ping, download and upload) or a test file (Hetzner FSN/NBG/HEL and OVH by
default: ping and download only; set your own list in `speed_targets`). Ping is the median TCP connect time.
4 parallel connections, at most 100 MB down and 40 MB up, each part capped at 10 s. The bot measures its own
server itself; other servers run it in the agent (`speedtest [URL]`: Cloudflare from agent v10, other targets from v11).

## IP blocking

The "🚫 Block IP" button under an SSH brute-force alert, or `/ban IP`, adds a `ufw deny from IP` rule tagged `monitor-bot`. Local and reserved addresses and IPs with a currently open SSH session are never blocked; only the bot's own blocks can be removed from the bot.

**Auto-ban**: 10 or more failed SSH logins from one IP within 10 minutes blocks it for 24 hours. Threshold, duration and the switch are in "🛡 Security". IPs with a successful SSH login in the last 30 days, IPs in `autoban_whitelist` and open sessions are never auto-banned.

Note: Docker bypasses ufw for published container ports (`-p 8080:80`). Close those with rules in the `DOCKER-USER` chain or publish them on 127.0.0.1 only.

## Backups

`/backup` or **Settings → 💾 Backups**.
- **Bot backup** daily at 03:45: `config.yaml`, `settings.json`, `state.json`, `actions.log`, a live copy of `metrics.db` and the history of other servers (`metrics-NAME.db`), kept 14 copies in `/var/lib/monitor_bot/backups`.
- **Other backups**: folders listed in `/etc/monitor-bot/backup-watch` with a maximum age. The bot warns if the newest backup is too old, missing, or much smaller than the previous one.
- **📤 Send**: the bot backup or the newest backup from any watched folder arrives as a Telegram file (up to 45 MB), optionally daily.
- **Copies on a PC**: a Windows PC pulls the latest backups once a day over SSH with a key restricted to a single command (`pull-stream`), checks SHA256 sums and keeps 30 copies. Setup scripts are in `deploy/pc/`. The bot warns if the PC hasn't pulled for more than 3 days.
- **Restore test** every Sunday at 04:30: the bot unpacks its own backup, reads `config.yaml` and runs `PRAGMA integrity_check` on `metrics.db`; the helper reads other archives in full to catch truncated or corrupt ones.

## Actions from Telegram

`/actions`: restart a container or service, stop a process, clean up junk, reboot the server. Every action needs a confirmation (a reboot needs two) and is written to `actions.log`.

"🧹 Cleanup" in any server card or `/clean [server]` first shows what can be removed and how much space it frees, by category: untagged Docker images and build cache, systemd journal above 200 MB, apt cache, rotated logs and crash reports older than 7 days, old `NAME.bak-label` copies in system folders (the two newest of each name are kept, only copies older than 3 days go) and unneeded packages/old kernels (`apt autoremove`, unchecked by default). Untick what you want to keep, confirm, and the bot reports what was freed. Bot and database backups, containers, volumes and current logs are never touched. The helper (`clean-scan`, `clean`, run in its own systemd unit) cleans the main server, agent v14 the others.

"⬆️ Update" buttons sit under the "🐳 New Docker image versions" notice (and on "Settings → Docker → 🔎 Check images now"), one per container with a new version. After a confirmation the bot runs `docker compose pull` for that container's service; if the image really changed, databases (postgres, mysql/mariadb) are dumped to `/var/backups/monitor-image-update` first (last three per container; if the dump fails, the container is left alone), then `docker compose up -d --no-deps` recreates only that service and the bot waits for it to run (and be healthy). The reply shows the old and new image ID, the dump and the container state. Only docker compose containers, one update at a time. The helper (`image-update`, in its own systemd unit) updates the main server, agent v15 the others.

Everything that needs root goes through the helper `deploy/monitor-bot-action`, which validates its arguments: services only from `/etc/monitor-bot/allowed-services`; no kernel, system or apt/dpkg processes; Docker limited to reading state and logs and restarting a container. The bot's user **must not be in the `docker` group**, since that group is equivalent to root.

```
sudo install -o root -g root -m 755 deploy/monitor-bot-action /usr/local/sbin/monitor-bot-action
sudo install -o root -g root -m 440 deploy/sudoers-monitor-bot /etc/sudoers.d/monitor-bot
sudo visudo -cf /etc/sudoers.d/monitor-bot
sudo install -D -o root -g root -m 644 deploy/allowed-services /etc/monitor-bot/allowed-services
```
Turn everything off with `actions_enabled: false` in `config.yaml`.

## Package updates

With several servers, **⬆️ Updates** at the bottom of the chat (or `/updates`) shows one report for all of them: how many updates each server is waiting for, which are security ones, whether a reboot is needed. "🛡 Security on all" and "⬆️ Everything on all" install on every server at once after one confirmation (unreachable or busy servers are skipped); there are also buttons per server. "🔄 Reboot name" appears only when that server needs a reboot and no installation is running there; it asks for confirmation twice. The result for each server arrives as a separate message. On other servers "security" runs `unattended-upgrade`, i.e. whatever its settings allow there. The phone app has the same screen: Servers → Server updates.

For a single server: `/updates`: available Ubuntu updates (security ones first) with old → new versions and whether a reboot is needed. Buttons to re-check (`apt-get update`), install security updates only, or install all (`apt-get upgrade`). Installation runs in a separate systemd unit, so restarting services (including the bot) does not interrupt it, and the bot reports what was upgraded and what still needs a reboot. The server never reboots on its own.

## Self-update

**Settings → ⬆️ Update bot** shows the installed version and what's new on `main`. "⬆️ Update" downloads the new code, runs its tests as the bot user, keeps a backup of the current code, installs, restarts, checks after 30 seconds that the service is healthy, and rolls back automatically if not. The helper, sudoers and service file are never updated automatically, so code from GitHub cannot widen the bot's privileges.

## Phone app

The bot serves data to an Android app through a small **read-only** API (`api.py`): server summary, cards, charts,
active alerts, incident log, report. The API is not exposed to the internet: it listens on a private
[Tailscale](https://tailscale.com) address, and the phone joins the same network with the Tailscale app.

1. On the server install Tailscale and log in: `curl -fsSL https://tailscale.com/install.sh | sh`, `tailscale up`;
   the server address is `tailscale ip -4` (100.x.y.z). No ufw changes are needed.
2. In `config.yaml`:
   ```yaml
   api:
     listen: 100.101.102.103
     port: 8787
   ```
   and restart the bot. If the Tailscale address is not up yet, the bot retries every minute.
3. In Telegram: `/app add Phone` — the bot sends a QR code with the address and token (deleted after 5 min).
   Only the SHA-256 of the token is stored in `settings.json`. `/app` lists devices, `/app revoke Phone` revokes one.

Requests: `GET /api/v1/ping`, `/servers`, `/servers/ID` (`local` or another server's name), `/servers/ID/chart?period=24h`,
`/alerts`, `/incidents?n=30`, `/report?period=d|w|m|pm` with the header `Authorization: Bearer TOKEN`.
Actions (restart a container or service, update an image, cleanup, stop a process, ban/unban an IP, reboot) are available only to a
device connected with `/app full Phone`. Each takes two steps, like the bot's buttons (`POST /api/v1/actions/prepare` →
confirmation text, `POST /api/v1/actions/confirm`; reboot needs two confirmations), runs in the background
(`GET /api/v1/actions/job`), and its start and result are also posted to Telegram. The action log marks them `app:Name`.
The same device can use the alert buttons: "✔️ Got it", "💤 1 h", "Ack all", 🔕 mute and 🔧 maintenance
(`POST /api/v1/alerts/ack|snooze|ackall|mute|maint`). Tapping a push opens the message itself (push comes for every bot message, not only alerts), with a button to the Alerts tab. A server screen has “Processes” (by CPU or memory) and “Logs” (containers and services, 50 or 200 lines) tabs. “More → Push notifications” has an “Alerts only” switch: reports, summaries, hosting news, plan stock and action results then go to Telegram only.
`/app test` sends a test push to every phone with notifications on. In the app, “Check push” (now, or in 30 s with the screen
off) shows how many seconds a push took to reach this phone and what to allow in the battery settings if Android held it back
(`POST /api/v1/push/test`). Without a connection the app shows the last data with its time. The "🖥 Servers" home screen widget shows a line
per server (CPU/RAM/disk, alert count) and refreshes every 30 min, when the app opens and after a push (at once after an
alarm, otherwise at most every 5 min). Several widgets can show different servers: "More → 🧩 Widgets". "More → 🔒 Sign in with
fingerprint" locks the app itself (off by default).
"More → ➕ Плитка в шторку" (Android 13+) adds a quick settings tile with the alert count and unreachable servers; it asks the bot
only while the shade is open. Long-press the app icon for shortcuts to Servers, Alerts and Report.
Before running an action the app asks for a fingerprint (or the phone PIN); turn it off in "More → 🔒 Fingerprint before actions".
10 wrong tokens from one IP within 10 minutes block that IP for 10 minutes. When a device shows up from a new address,
the bot reports it in Telegram.

**App without Tailscale on the phone — “Monitor · Funnel”.** A separate build of the same app (package
`io.github.testbox017lab.monitor.funnel`, purple icon) installs next to the main one and reaches the bot through
[Tailscale Funnel](https://tailscale.com/kb/1223/funnel), a public HTTPS address `https://server.tailnet.ts.net`.
Only the `/api/v1` path is exposed, and the phone does not need Tailscale.
1. On the server first check what is already published: `tailscale serve status`, `tailscale funnel status` (leave
   others alone). Then `tailscale funnel --bg --https=443 --set-path=/api/v1 http://100.101.102.103:8787/api/v1`
   (address and port from `api:`); if 443 with `/api/v1` is taken by another bot, use `--https=8443` and the address
   with the port. The first run prints a link to allow Funnel in the Tailscale admin console; approve it and repeat
   the command. Turn off: `tailscale funnel --https=443 off`.
2. Add `funnel_url: https://server.tailnet.ts.net` (with `:8443` if so) to the `api:` section of `config.yaml` and
   restart the bot. Without `funnel_url`, requests through Funnel get 403 — this is the off switch.
3. In Telegram, `/app add Name`: the QR code now works for both builds (it carries both addresses). With both apps on
   one phone, give the second one another name: `/app add` with the same name replaces the device.

Protection: tailscaled marks internet requests with `Tailscale-Funnel-Request` (strips a forged one) and puts the real
IP into `X-Forwarded-For`; limits use it: at most 120 requests a minute per IP and 10 wrong tokens in 10 minutes. Over
Funnel the QR token only works for exchanging it for a permanent one (`POST /api/v1/link`) and only for 10 minutes;
the app exchanges it at once and the bot deletes the QR message right away. Over Tailscale the QR token works as
before (older app versions). New device IPs over Funnel are not reported (mobile IPs change often), only the first
connection; the last address shows in `/app` with 🌐.
The main app, connected through Tailscale, is not let in through Funnel: its token is useless from the internet.
`funnel_actions: false` in the `api:` section leaves Funnel view-only: no actions, acknowledging or muting alerts, speed
test or update check (over Tailscale they work as usual). The speed test and the update check load the server, so they
always need a token with actions (`/app full Name`).
Push for Funnel: add a second Android app `io.github.testbox017lab.monitor.funnel` to the same Firebase project,
download the new `google-services.json` (it lists both apps) and replace the file on the server; the service account
key stays the same.

**Push notifications** (`push.py`): everything the bot sends to Telegram also reaches the app through Firebase Cloud
Messaging (messages that are silent in Telegram go to a quiet notification channel). One-time setup:
1. In the [Firebase console](https://console.firebase.google.com) create a project (no Google Analytics needed), add an
   Android app with package name `io.github.testbox017lab.monitor` and download `google-services.json` (skip the SDK steps).
2. "Project settings → Service accounts → Generate new private key" gives the service account key. It is a secret:
   keep it out of the repository and chats.
3. Put both files on the server, e.g. in `/var/lib/monitor_bot/` (owner `monitor`, mode 600), and in `config.yaml`:
   ```yaml
   push:
     service_account: /var/lib/monitor_bot/firebase-service-account.json
     google_services: /var/lib/monitor_bot/google-services.json
   ```
   then restart the bot. The app gets the Firebase settings from the bot (`GET /api/v1/push`), so the APK is the same
   for everyone and has no `google-services.json` inside. The phone turns push on by itself at start (asking for the
   notification permission); turn it off in "More → 🔔 Push notifications". Requires `cryptography` (in `requirements.txt`).

## Windows app

“Monitor” for a PC: the same screens and actions as on the phone, a tray icon and Windows notifications. Installer:
[Monitor-Setup.exe](https://github.com/testbox017-lab/server-monitor-bot/releases/download/win-latest/Monitor-Setup.exe). To connect, send
`/app full PC` (`/app add PC` for view only) and paste the link in the app; no Tailscale on the PC if Funnel is on. The app asks the bot for new messages every
30 s (`GET /api/v1/events`, the last 300 are kept in `events.db`). Details (in Russian): [windows/README.md](windows/README.md).

## Installation

1. Create a bot with @BotFather and get the token.
2. On the server:
   ```
   python -m venv venv
   venv/bin/pip install -r requirements.txt      # Windows: venv\Scripts\pip install -r requirements.txt
   cp config.example.yaml config.yaml            # Windows: copy config.example.yaml config.yaml
   ```
3. Put the `token` into `config.yaml`, run `python bot.py` and send `/start` to the bot. It replies with your chat_id; add it to `allowed_chats` and restart.
4. Fill in `services`, `processes`, and adjust thresholds if needed.

## Autostart

- **Linux:** `deploy/monitor-bot.service` (instructions inside the file). Settings and state go to `/var/lib/monitor_bot`.
- **Windows:** Task Scheduler, trigger "At startup", action `venv\Scripts\pythonw.exe bot.py config.yaml`, working directory = the bot folder, "Run for all users". Or a service via NSSM.

## Tests

```
python -m unittest discover tests
```

Tests run on GitHub Actions for every PR and push to `main` (`.github/workflows/tests.yml`).
