# ТЗ — zadarma_odoo (Zadarma VoIP Integration for Odoo 17)

> Повний чеклист реалізованих та запланованих функцій.
> ✅ — готово | 🔲 — заплановано | ❌ — скасовано

---

## Фаза 1 — Базова інтеграція (Production) ✅

### Моделі та архітектура

| Функція | Статус |
|---------|--------|
| `zadarma.call` — модель запису дзвінка | ✅ |
| `zadarma.import` — TransientModel для ретроімпорту | ✅ |
| Розширення `res.company` — API credentials | ✅ |
| Розширення `res.users` — SIP ID поле | ✅ |
| Розширення `res.partner` — Smart Button + список дзвінків | ✅ |
| Розширення `crm.lead` — лічильник дзвінків | ✅ |

### Webhook обробка

| Подія | Статус | Примітка |
|-------|--------|----------|
| `NOTIFY_END` — вхідний PBX дзвінок | ✅ | caller_id → phone |
| `NOTIFY_OUT_END` — вихідний (усі calltype) | ✅ | v17.0.1.7.1: прибрано фільтр `callback_leg2` (verified: prod шле `normal`) |
| `NOTIFY_RECORD` — запис розмови готовий | ✅ | MP3 → filestore |
| GET echo верифікація Zadarma | ✅ | `?zd_echo=...` |
| Дедублікація за `call_id` | ✅ | |

### Click-to-Call

| Функція | Статус |
|---------|--------|
| `action_zadarma_call()` на `res.partner` | ✅ |
| Zadarma Callback API: `GET /v1/request/callback/` | ✅ |
| Номер клієнта з `+` prefix (CallerID routing) | ✅ |
| Параметр `sip=` для CallerID-by-destination | ✅ |
| CallerID routing `+380*` → UA / `+48*` → PL (в Zadarma кабінеті) | ✅ |

### Записи розмов

| Функція | Статус |
|---------|--------|
| Завантаження MP3 через тимчасовий URL | ✅ |
| Збереження в `ir.attachment` (постійне) | ✅ |
| `recording_url` → `/web/content/{id}?download=true` | ✅ |
| Fallback: тимчасовий URL якщо завантаження зламалось | ✅ |

### Ретроспективний імпорт

| Функція | Статус |
|---------|--------|
| Imпорт за довільний діапазон дат | ✅ |
| Пагінація `skip/limit=1000`, затримка 1с | ✅ |
| HTTP 429 retry (3 спроби, затримки 3/6/9 сек) | ✅ |
| Дедублікація: існуючі `call_id` пропускаються | ✅ |
| Нотатки позначаються `(імпорт)` | ✅ |

### Бізнес-логіка

| Функція | Статус |
|---------|--------|
| Визначення напрямку за довжиною caller_id (≤5 цифр = вихідний) | ✅ |
| Пошук партнера (SQL suffix, останні 9 цифр) | ✅ |
| Пріоритет партнерів з нечисловими іменами | ✅ |
| Авто-створення ліда для невідомих номерів | ✅ |
| **Авто-створення ліда для answered calls з існуючим partner** | ✅ v17.0.1.10.0 (PR #15) |
| **user_id fallback chain (SIP → partner.user_id → lead.user_id)** | ✅ v17.0.1.10.0 (PR #13) |
| **First-call ownership: outbound → partner.user_id auto-set** | ✅ v17.0.1.10.0 (PR #13) |
| Chatter нотатка від імені менеджера (за SIP ID) | ✅ |
| HMAC-SHA1 підпис запитів (warning mode, enforce TBD) | 🟡 v17.0.1.10.0 — warning only (PR #13) |

### Кольорове маркування (PR #11 → #12 → #14, фінальна логіка)

| Функція | Статус |
|---------|--------|
| Колір рядка списку = колір менеджера | ✅ v17.0.1.10.0 (PR #14) |
| Cyan = Юрій · Green = Ангеліна · Blue = Володимир · Grey = «нічий» | ✅ |
| Red = спам (phone.blacklist) | ✅ |
| Yellow = пропущений вхідний на БУДЬ-який DID | ✅ v17.0.1.10.0 (PR #15) |
| Без окремої колонки «Тег» — все через row background через SCSS | ✅ |
| SCSS asset `web.assets_backend` scoped `o_zadarma_call_list` | ✅ |

### Аудит-фікси (PR #13 + #15)

| Категорія | Функція | Статус |
|-----------|---------|--------|
| 🔴 Performance | Lambda fix у `zadarma_import.date_to` | ✅ PR #13 |
| 🔴 Performance | `@api.depends` на `_compute_zadarma_call_count` | ✅ PR #13 |
| 🔴 Security | HMAC verification (warning mode) | ✅ PR #13 — enforce TBD |
| 🟡 Performance | DB indexes на `date_start`, `status`, `user_id`, `direction` | ✅ PR #15 |
| 🟡 Reliability | Cron priority 10/20/30/40 (без burst Zadarma API) | ✅ PR #15 |
| 🟡 Logic | Voicemail rule на БУДЬ-який DID (не тільки старий) | ✅ PR #15 |
| 🟢 Reliability | `UNIQUE` SQL constraint на `call_id` | ✅ PR #15 |
| 🟢 UX | Chatter (`mail.thread`) на формі дзвінка | ✅ PR #15 |
| 🟢 Code quality | Dedup `_normalize_phone` (webhook → model) | ✅ PR #15 |

---

## Фаза 2 — Розширення (Roadmap)

### IVR та привітання

| Функція | Статус |
|---------|--------|
| Голосове привітання для +48 (польська мова) | 🔲 |
| Голосове привітання для +380 (українська мова) | 🔲 |
| GDPR/RODO попередження про запис (для +48) | 🔲 |
| IVR черга — налаштування в Zadarma | 🔲 |

### Картка партнера

| Функція | Статус |
|---------|--------|
| Smart Button "Дзвінки" у верхній частині картки | ✅ (лічильник є) |
| Окрема вкладка дзвінків (не лише в Chatter) | 🔲 |
| Список каналів клієнта (окрема вкладка) | 🔲 |

### Безпека та цілісність даних

| Функція | Статус |
|---------|--------|
| HTML cleanup в Chatter (рендеринг тегів) | ✅ |
| Read-only для `zadarma.call` (блокування Create/Delete/Edit) | 🔲 |
| Call Loop Prevention (через Zadarma кабінет) | ✅ (задокументовано) |

### Multi-user

| Функція | Статус |
|---------|--------|
| SIP `100` (менеджер 1) | ✅ |
| SIP `101`, `102`, `103` | ✅ |
| Тестування multi-user статистики | 🔲 |

### Технічний борг

| Функція | Статус |
|---------|--------|
| `zadarma_callerid_rules` — очистити або реалізувати | 🔲 |
| Timezone handling (Zadarma → UTC) | 🔲 |
| S3/зовнішнє сховище для записів (при потребі) | 🔲 |

### Залишилось після сесії 2026-05-26

| Категорія | Функція | Пріоритет |
|-----------|---------|-----------|
| Security | HMAC enforce mode (після перевірки прод-логів variant A/B) | 🔴 окремий PR |
| Security | SIP password ext 105 (leaked на скрін — на боці Zadarma admin) | 🔴 user task |
| Multi-company | `company_id` на `zadarma.call` + `ir.rule` для record-level security | 🟡 |
| UX | Search view з фільтрами «Сьогодні», «Пропущені», «Мої» | 🟡 |
| UX | Group_by статус / менеджер у списку | 🟢 |
| Hand-off | Партнер.user_id зміна → chatter post + activity новому менеджеру | 🟢 окремий PR (planned) |
| App Store | `tests/` директорія з unittest | ⚪ |
| App Store | `.po` файли для i18n (зараз UA inline у label) | ⚪ |
| App Store | `CHANGELOG.md`, `README.md` | ⚪ |
| App Store | banner 1280×720, screenshots | ⚪ |

### Версіонування

- Поточна версія прода: **17.0.1.10.0** (2026-05-26 пізно ввечері)
- Принцип: одна сесія роботи = один мінорний bump, не кожен PR (memory `feedback_version_bump.md`)
- Наступний bump → 17.0.1.11.0 при початку нової фази (Phase 2, наприклад IVR)
