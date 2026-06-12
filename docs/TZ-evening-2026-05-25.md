# ТЗ на вечір 2026-05-25 — `zadarma_odoo`

> Контекст: за денну сесію закрито 4 PR (multi-ext mapping, recording recovery, rate-limit fix, webhook outbound filter + archived partners). Лишилось 4 завдання — щоб довершити план з [memory: project_zadarma_odoo_lead_partner_link_bug_2026-05-25].

Поточна гілка main = **17.0.1.8.0**. Усі ТЗ нижче — окремий PR кожне.

---

## Загальні правила (читай перед стартом будь-якого PR)

1. `/Users/admin/Developer/Fayna-Projects/CLAUDE.md` — обов'язкове. Зокрема:
   - **Research before code.** Кожне твердження — перевір grep / SQL / API. Без вигадок.
   - Українською у коментарях / commit body / PR description.
   - Один комміт = один PR. Не мерджити. Не деплоїти на прод сам — це робить людина.
   - `ruff format` + `ruff check` мають бути зеленими перед коммітом.
2. Шаблон workflow:
   ```bash
   cd /Users/admin/Developer/Fayna-Projects/zadarma_odoo
   git checkout main && git pull
   git checkout -b <feature-branch>
   # ... код, ruff format, ruff check ...
   git add -A && git commit -m "..."
   git push -u origin <feature-branch>
   gh pr create --title "..." --body "..."
   ```
3. Bump version у `__manifest__.py` для кожного PR (різні версії — щоб не конфліктували).

## Перевірені патерни вже у репо — переvикористовуй, не дублюй

| Що | Де |
|---|---|
| HMAC-SHA1 sig + 429+body rate-limit detection | `models/zadarma_import.py::_zadarma_get` |
| Constants `_API_CALL_SPACING=1.0`, `_API_MAX_RETRIES=3`, `_API_BACKOFF`, `_is_zadarma_rate_limited()` | `models/zadarma_call.py` верх файлу |
| Scheduled cron skeleton | `models/zadarma_call.py::cron_recover_missing_recordings` |
| Cron XML registration | `data/ir_cron.xml` |
| Server action для multi-select tree | `views/zadarma_views.xml::server_action_recover_recording` |
| Manual form button | `views/zadarma_views.xml` `<header><button name="action_recover_recording"...>` |
| SIP→user resolver через нову модель | `models/zadarma_call.py::_find_user_for_sip(sip)` |
| Partner lookup з архівними + kw_phone_search | `controllers/webhook.py::_find_partner(norm_phone)` |
| Lead lookup | `models/zadarma_call.py::_find_existing_lead(partner, norm_phone)` |
| Phone normalization | `re.sub(r'\D', '', str(phone))` |

---

## PR #5 — Backfill `zadarma.call.user_id` для існуючих outbound

**Версія:** 17.0.1.8.0 → **17.0.1.8.1** (patch).
**Гілка:** `feat/backfill-user-id`.

### Сценарій

На проді **351 з 356** outbound-рядків `zadarma_call` мають `user_id=NULL`. Це історія до PR #1 + до multi-ext mapping. Тепер у нас є `res.users.zadarma.extension` із мапінгом ext→user, можемо backfill.

### Як працює

Statistics API `/v1/statistics/pbx/` повертає для **outbound** payload з полем `sip = <ext>` (короткий номер). Webhook NOTIFY_OUT_END дає те саме у полі `internal`. Підтверджено у попередній сесії — `_zadarma_import.py:145` уже використовує `sip` для визначення is_outbound.

### Goal

Новий `@api.model cron_recover_missing_user_ids(days=60, limit=100)` на `zadarma.call`:

1. `search([('user_id', '=', False), ('direction', '=', 'outbound'), ('date_start', '>=', cutoff), ('call_id', '!=', False)], limit=limit)`
2. Згрупувати по `date_start::date` (унікальні YYYY-MM-DD).
3. Для кожної дати: тягнути `/v1/statistics/pbx/?start=YYYY-MM-DD 00:00:00&end=YYYY-MM-DD 23:59:59` paginated (skip/limit=1000).
4. Для кожного stats row, якщо `stats.call_id` є у нашій вибірці і це outbound: `_find_user_for_sip(stats['sip'])` → write `user_id`.
5. Pacing 1 req/sec між API-викликами.

### Також

- Кнопка на формі `zadarma.call` «Перематчити менеджера» (`action_recover_user_id`) — для одного рядка, ширина 24h довкола `date_start`.
- Server action для multi-select у tree «Перематчити менеджерів».
- Реєстрація cron у `data/ir_cron.xml`, daily, active=True.

### Verification gates

1. SSH read-only, верифікувати `sip` field у stats payload — пробити через `odoo shell` (див. patern у попередній сесії: `scp probe.py campscout:/tmp` → `docker cp` → `docker exec odoo shell --no-http < probe.py`).
2. Idempotent — повторний прохід нічого не ламає.
3. `ruff format && ruff check` зелені.

### Out of scope

Жодних SMS/Telegram/color-tags. Не деплоїти на прод.

---

## PR #6 — Orphan re-match (Баг Г)

**Версія:** 17.0.1.8.0 → **17.0.1.8.2** (patch — не конфліктує з PR #5 якщо мерджити в порядку).
**Гілка:** `feat/orphan-lead-rematch`.

### Сценарій

Коли клієнт телефонує а партнера ще немає → webhook створює auto-лід `Дзвінок: +48xxx` (без `partner_id`). Через час партнера створюють вручну (Meta webhook / ручний контакт / імпорт). Лід і `zadarma_call` стають zombie. Перевірити:

```bash
ssh campscout "sudo docker exec campscout_db psql -U odoo campscout -t -A -c \"SELECT COUNT(*) FROM crm_lead WHERE name LIKE 'Дзвінок:%%' AND partner_id IS NULL AND probability < 100;\""
```

### Goal

Cron + manual button + multi-select server action. Для кожного `crm.lead`:
- `name ILIKE 'Дзвінок:%'`
- `partner_id IS NULL`
- `probability < 100`
- `create_date >= now() - days` (default 30)
- `limit` (default 100)

Логіка:

1. Парсити phone з `lead.phone` або з `name` (substring після `'Дзвінок: '`), нормалізувати.
2. `_find_partner(norm_phone)` — використовує kw_phone_search + архівні (PR #1 patern).
3. Якщо знайдено: `lead.write({'partner_id': partner.id})`.
4. Знайти всі `zadarma_call WHERE lead_id=this.id AND partner_id IS NULL` → встановити `partner_id`.
5. **Smart merge**: пошук інших open leads на тому самому партнері. Якщо рівно ОДИН — `lead.merge_opportunity(env, this.id, other.id)` (Odoo standard). Якщо 0 чи >1 — тільки прив'язати + log + лишити людині.
6. Те саме окремою гілкою: для `zadarma.call` з `partner_id IS NULL` (через `_find_partner` напряму).

### Verification gates

- Idempotent — повторний прохід не дублює action / chatter.
- Sample 2-3 orphan-лідів — перевірити що `_find_partner` тепер знайде партнера (бо PR #1 виправив archived-фільтр).
- `ruff format && ruff check` зелені.

### Out of scope

Не додавати поля до `crm.lead`/`zadarma.call` — domain query достатньо для idempotency.

---

## PR #7 — Color tags + missed-call activity

**Версія:** 17.0.1.8.0 → **17.0.1.9.0** (minor — нова модель `zadarma.spam.number`, нове поле `color` + kanban view).
**Гілка:** `feat/color-tags-missed-activity`.

### Goal

#### A. Color tags

Поле `color = fields.Integer(compute='_compute_color', store=True)` на `zadarma.call`. Compute залежить від `(status, direction, user_id, phone_number)`:

- 🔴 Спам/колектор — `phone_number` matches `zadarma.spam.number.phone` (нова модель, спочатку порожня; user наповнює через UI)
- 🟡 Missed voicemail — `status='cancel' AND direction='inbound' AND phone_number ILIKE '%48459568854%'` (старий DID, перенаправлено на voicemail — див. [memory: project_zadarma_callerid_switch_2026-05-25])
- 🟣 Answered без owner — `status='answered' AND user_id IS NULL`
- 🔵 Юрій — `user_id.login == 'yakovy1971@gmail.com'`
- 🟢 Anhelina — `user_id.login == 'iegorova.li23@gmail.com'`
- ⚫ Volodymyr — `user_id.login == 'admin@campscout.eu'`

**Verification gate:** дослідити Odoo 17 точне mapping `color: int → CSS class`. Дивитись `odoo/addons/web/static/src/scss/colors.scss` АБО `o_kanban_color_*` класи у `odoo/odoo@17.0`. Не вгадувати — у memory є мої припущення (1/9/4/3/10/8), вони МОЖУТЬ бути неточні. Підтвердити з джерелом і задокументувати у PR body.

Додати kanban view `view_zadarma_call_kanban` з полем `<field name="color"/>` + grouping by `status`.

#### B. Missed-call activity

Для кожного inbound з `status='cancel'` (або outbound теж — обговорюй) — створити одне `mail.activity` "Передзвонити <phone>":
- На `crm.lead` (якщо є) або `res.partner`. Webhook вже створює `Дзвінок: +xxx` лід для unknown — використати.
- Assigned до `partner.user_id` якщо є, інакше Юрій (`yakovy1971@gmail.com`) як fallback.
- Due in 1 day.

**Idempotent:** додати поле `zadarma_call_id = fields.Many2one('zadarma.call')` на `mail.activity` (через inherit). Перед `create` — `search([('zadarma_call_id', '=', call.id)])`; якщо є — skip.

Hook в `controllers/webhook.py::_process_call_end` (inbound) + `_process_outbound_call_end` (тільки якщо `status='cancel'`).

### Verification gates

1. Color palette — підтвердити з Odoo 17 source (URL у PR body).
2. Activity has `res_model` + `res_id` — webhook вже створює лід для unknown → завжди є target.
3. `ruff format && ruff check` зелені.
4. Idempotency: webhook `call_id` dedup вже блокує повторне створення `zadarma.call`; `zadarma_call_id` на mail.activity — doubly safe.

### Out of scope

- SMS / Telegram — окремий PR (потребує конфіг chat_id + бот токен у `res.users` / `res.company`).
- Не наповнювати spam list — створити модель + порожню tree view + ACL, user додає UI.

---

## #8 — Inbound recordings: **дослідження ЗАВЕРШЕНО** ✅

Звіт: [`docs/inbound-recording-diagnosis-2026-05-25.md`](inbound-recording-diagnosis-2026-05-25.md).

### Корінь проблеми

**Не код, а Zadarma per-extension setting.** З 155 inbound NOTIFY_END у логах (03.05–25.05): **152** мають `is_recorded=0` (Zadarma сам не записував), **3** мають `is_recorded=1` — і всі 3 успішно скачались і збереглись через наш webhook flow. Усі 3 recorded landed на ext **101 (Юрій)**.

### Action item для user (НЕ КОД)

У Zadarma web UI: **My PBX → Internal numbers → [ext] → Call recording → on_store** — увімкнути для:
- ext **100** (Volodymyr desktop)
- ext **102** (Iryna)
- ext **103** (Volodymyr mobile)
- ext **104** (Anhelina mobile)
- ext **105** (Anhelina MicroSIP)

Eкстеншн 101 (Юрій) вже працює — лишити як є.

API-еквівалент (якщо треба батч): `PUT /v1/pbx/internal/recording/` з параметрами `id=<ext>&status=on_store`.

### Чого НЕ робити

Не писати код-фікс для inbound recording — webhook flow вже коректний. Перевірити це знову після увімкнення в UI через 1 живий inbound на ext != 101.

---

## Послідовність для рев'юера / виконавця

1. PR #5 → merge → deploy
2. PR #6 → merge → deploy (потребує `_find_partner` патернів з PR #1, які вже на main)
3. PR #7 → merge → deploy
4. Дослідження #8 — паралельно у будь-який момент.

## Memory-файли для контексту

- `~/.claude/projects/-Users-admin/memory/project_zadarma_odoo_lead_partner_link_bug_2026-05-25.md` — повна історія багу + всі 7 пунктів TODO.
- `~/.claude/projects/-Users-admin/memory/project_zadarma_odoo_recording_recovery_2026-05-25.md` — стан PR #1+#2+#3+#4 deploy.
- `~/.claude/projects/-Users-admin/memory/project_zadarma_callerid_switch_2026-05-25.md` — ext-мапа, voicemail на старому DID.
- `~/.claude/projects/-Users-admin/memory/feedback_verify_dont_assert.md` — правило перевірки джерел.

## Кодові слова з CLAUDE.md

- «збережи» → підсумок у LOG.md + оновити memory.
- «синхронізуй» → fayna-core-configs `git pull` + SYNC-CHECK.md.
