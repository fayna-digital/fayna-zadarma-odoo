# Odoo 17 Zadarma Телефонія — Автологування, Запис, Click-to-Call, SMS

![Odoo Version](https://img.shields.io/badge/Odoo-17.0%20Community-purple)
![Python](https://img.shields.io/badge/Python-3.10+-blue)
![Zadarma](https://img.shields.io/badge/Zadarma-API%20v1-red)
![License](https://img.shields.io/badge/License-LGPL--3-green.svg)
![Status](https://img.shields.io/badge/Status-Production-brightgreen)

**Розроблено [Fayna Digital](https://www.fayna.agency) для CampScout**
**Автор: Volodymyr Shevchenko**

---

Інтеграція хмарної АТС **Zadarma** з Odoo 17 CRM. Кожен вхідний та вихідний дзвінок автоматично фіксується і прив'язується до `res.partner` та `crm.lead`, з повним MP3-записом, прикріпленим до чатера. Підтримує click-to-call з картки партнера, SMS через API Zadarma та автостворення лідів при пропущених дзвінках з невідомих номерів.

Еталонне розгортання: [CampScout](https://campscout.eu).

---

## Можливості

- **Автологування дзвінків** — webhook Zadarma → записи `zadarma.call` (`NOTIFY_START`, `NOTIFY_ANSWER`, `NOTIFY_END`, `NOTIFY_RECORD`)
- **Запис розмов** — MP3 автозавантажується і прикріплюється до чатера партнера/ліда
- **Click-to-call** — кнопка у формі `res.partner` → Zadarma API ініціює дзвінок на внутрішній номер менеджера
- **Автолід** — невідомий абонент → новий `crm.lead` з UTM=phone, призначений менеджеру за внутрішнім номером
- **SMS через Zadarma** — модель `zadarma.sms.message` + майстер масової відправки
- **Визначення менеджера** — внутрішній номер → відповідність `res.users`, автоатрибуція
- **Масовий імпорт** — чанк-імпорт через Statistics API Zadarma з прогресом та можливістю відновлення
- **Аналітика SMS** — відсоток доставки, розбивка статусів по партнеру
- **Відстеження результату дзвінка** — answered / busy / no_answer / failed

---

## Архітектура

```
zadarma-odoo/
├── models/
│   ├── zadarma_call.py                # Основна модель дзвінка (один запис на дзвінок)
│   ├── zadarma_import.py              # TransientModel майстер масового імпорту
│   ├── res_company.py                 # Поля компанії: облікові дані Zadarma
│   ├── res_users.py                   # Відповідність внутрішніх номерів користувачам
│   ├── res_partner.py                 # Нормалізований пошук за телефоном
│   └── partner_lead_ext.py            # Автостворення ліда з пропущених дзвінків
├── controllers/
│   └── main.py                        # Endpoint /zadarma/webhook
├── views/
│   ├── zadarma_views.xml              # Список/форма дзвінків, кнопка дії
│   ├── sms_stats_views.xml            # Аналітика SMS
│   ├── res_company_views.xml          # Налаштування облікових даних
│   ├── res_users_views.xml            # Налаштування внутрішніх номерів
│   ├── partner_lead_views.xml         # Розширення партнера + ліда
│   └── zadarma_import_views.xml       # Майстер імпорту
├── security/
│   ├── zadarma_security.xml
│   └── ir.model.access.csv
├── static/description/
└── docs/
    ├── ARCHITECTURE.md
    ├── DEPLOYMENT.md
    └── RUNBOOK.md
```

---

## Технологічний стек

| Компонент | Технологія |
|-----------|-----------|
| ERP-фреймворк | Odoo 17.0 Community |
| Основні залежності | `base`, `crm`, `mail`, `sms` |
| АТС | Zadarma cloud (SIP + webhooks) |
| Версія API | Zadarma API v1 |
| Підпис | HMAC-SHA1 |
| Формат запису | MP3 (зберігається як `ir.attachment` постійно) |
| Автоатрибуція | Внутрішній номер → `res.users.zadarma_extension` |
| Версія модуля | 17.0.1.6.0 |
| Ліцензія | LGPL-3 |

---

## Встановлення

### 1. Клонування в custom-addons

```bash
cd /opt/<client>/custom-addons
git clone https://github.com/VladSh77/zadarma-odoo.git zadarma_odoo
```

### 2. Встановлення модуля

```bash
docker exec <client>_web odoo -c /etc/odoo/odoo.conf -d <db> \
    -i zadarma_odoo --stop-after-init --no-http
```

Або через UI: **Застосунки → Оновити список застосунків → пошук `Zadarma` → Встановити**.

### 3. Перезапуск Odoo

```bash
docker restart <client>_web
```

---

## Налаштування

### Крок 1 — Генерація облікових даних Zadarma API

1. Увійдіть на [my.zadarma.com](https://my.zadarma.com) → **Налаштування → API**
2. Згенеруйте **API Key** та **API Secret**
3. Скопіюйте обидва

### Крок 2 — Налаштування в Odoo

**Налаштування → Користувачі й компанії → Компанії → [активна компанія] → вкладка «Zadarma»**:

| Поле | Значення |
|-------|-------|
| Zadarma User Key | вставте API Key |
| Zadarma User Secret | вставте API Secret |
| Zadarma Webhook Secret | випадково згенерований рядок (наприклад `openssl rand -hex 32`) |

### Крок 3 — Призначення внутрішніх номерів користувачам

Для кожного менеджера:

1. **Налаштування → Користувачі → [користувач] → вкладка «Zadarma»**
2. **Внутрішній номер Zadarma** = внутрішній номер (наприклад `100`, `101`)
3. Повинен збігатися з внутрішнім номером, налаштованим у Zadarma АТС для цього менеджера

### Крок 4 — Реєстрація webhook у Zadarma

[my.zadarma.com](https://my.zadarma.com) → **Інтеграції → CRM / Зовнішні системи → Webhooks**:

- URL: `https://<your-odoo>.com/zadarma/webhook`
- Події: увімкніть `NOTIFY_START`, `NOTIFY_ANSWER`, `NOTIFY_END`, `NOTIFY_RECORD`
- Secret: вставте той самий webhook secret з налаштувань Odoo

---

## Використання

### Вхідний дзвінок

1. Клієнт дзвонить на ваш номер Zadarma
2. Zadarma АТС маршрутизує → вибирає внутрішній номер менеджера
3. Webhook `/zadarma/webhook` отримує послідовність подій:
   - `NOTIFY_START` → створюється `zadarma.call`, ідентифікується партнер або автоматично створюється лід
   - `NOTIFY_ANSWER` → менеджер атрибутується за внутрішнім номером
   - `NOTIFY_END` → записується тривалість, результат
   - `NOTIFY_RECORD` → завантажується MP3, прикріплюється до чатера
4. У чатері партнера/ліда з'являється повідомлення з деталями дзвінка + аудіоплеєром

### Click-to-call

1. Відкрийте форму партнера (`res.partner`)
2. Натисніть кнопку **Дзвінок** (значок телефону поруч з номером)
3. Zadarma API ініціює дзвінок:
   - Спочатку дзвонить на внутрішній номер менеджера
   - При відповіді → з'єднує з PSTN партнера
4. Слідує стандартний webhook-ланцюжок (тільки з `direction='out'`)

### SMS

```python
# З Odoo shell або flow-коду
env['zadarma.sms.message'].create({
    'partner_id': partner.id,
    'phone': partner.phone,
    'body': 'Ваше бронювання підтверджено на завтра о 14:00',
}).send()
```

### Масовий імпорт дзвінків

**Меню → Zadarma → Імпорт дзвінків**:

1. Вкажіть діапазон дат (від / до)
2. Натисніть **Запустити** — використовує Statistics API Zadarma, розмір чанку 50
3. Прогрес-бар оновлюється; можна зупинити і продовжити
4. Для тисяч дзвінків — 10-30 хвилин

---

## Webhook Flow (технічно)

```
1. Клієнт дзвонить на +48 XXX XXX XXX (ваш номер Zadarma)
2. Zadarma АТС маршрутизує дзвінок
3. POST https://<odoo>/zadarma/webhook (з підписом HMAC-SHA1)
4. Controller verify_signature() → відхиляє при невірному підписі
5. Диспетчеризація за типом події:
   ├── NOTIFY_START:
   │   ├── Створення zadarma.call (status='ringing')
   │   ├── Нормалізація телефону → пошук res.partner
   │   ├── Якщо партнера немає:
   │   │   └── Створення crm.lead (UTM=phone, призначається за внутрішнім номером)
   │
   ├── NOTIFY_ANSWER:
   │   └── Оновлення дзвінка (status='answered', user_id з внутрішнього номера)
   │
   ├── NOTIFY_END:
   │   ├── Оновлення дзвінка (ended_at, duration_sec, disposition)
   │   └── Публікація чатер-повідомлення на партнері / ліді
   │
   └── NOTIFY_RECORD:
       ├── Отримання recording_url з Zadarma API
       ├── Завантаження байтів MP3
       ├── Створення ir.attachment (public=False, permanent)
       └── Прив'язка до call.recording_attachment_id
       └── Чатер: "Запис доступний"
6. Повернення 200 OK
```

---

## Click-to-Call Flow (технічно)

```
1. Користувач натискає кнопку Дзвінок у формі res.partner
2. Frontend action → zadarma.call.make_call(partner_id)
3. Backend:
   a. Визначення абонента: env.user.zadarma_extension
   b. Визначення одержувача: partner.phone (нормалізований E.164)
   c. Виклик ZadarmaAPI.click_to_call(sip_from, sip_to)
4. Zadarma API:
   a. Ініціює дзвінок на SIP-внутрішній номер менеджера
   b. При відповіді менеджера → з'єднує з PSTN одержувача
5. Слідує звичайний вхідний webhook-ланцюжок (direction='out')
```

---

## Локальна розробка

```bash
git clone https://github.com/VladSh77/zadarma-odoo.git
cd zadarma-odoo

# Тимчасовий Odoo з підключеним модулем:
docker run -d --name test_odoo -v $(pwd)/..:/mnt/custom-addons \
    -p 8069:8069 odoo:17

# Симуляція webhook:
curl -X POST http://localhost:8069/zadarma/webhook \
    -d 'event=NOTIFY_START&call_start=2026-01-01+12:00:00&caller_id=+48123456789&called_did=+48987654321'
```

---

## Усунення несправностей

| Помилка | Причина | Виправлення |
|-------|-------|-----|
| Webhook не надходить | Публічний URL недоступний з Zadarma | `curl -vI https://<odoo>.com/zadarma/webhook` ззовні; перевірте SSL / firewall |
| Перевірка підпису не вдається | Невідповідність webhook secret | Синхронізуйте secret між налаштуваннями Odoo та Zadarma (точна відповідність, без пробілів) |
| Запис не прикріплюється | NOTIFY_RECORD не увімкнено АБО тариф не включає запис | my.zadarma.com → Webhooks → увімкніть NOTIFY_RECORD; перевірте тариф |
| Завантаження запису не вдається | Фільтр `allowed_ips` Zadarma блокує VPS | Додайте IP вашого Odoo VPS до whitelist API на my.zadarma.com |
| Click-to-call нічого не робить | Менеджеру не призначено внутрішній номер / не налаштовано в АТС | Налаштування → Користувачі → менеджер → встановіть `Внутрішній номер Zadarma`; перевірте в АТС |
| SMS не доставляється | Неправильний формат телефону (потрібен E.164 `+XX...`) | Нормалізуйте через `zadarma.call._normalize_phone(phone)` |
| Помилки 429 при масовому імпорті | Ліміт API Zadarma (~60 запитів/хв) | Майстер вже ділить на чанки по 50; якщо ліміт все ще перевищується — збільшіть інтервал паузи в `zadarma_import.py` |

---

## Доступ CRM

Стандартні дозволи Odoo CRM — окрема група модуля не потрібна. Користувачі з `sales_team.group_sale_salesman` або вище:

- Переглядати записи дзвінків, прив'язаних до своїх партнерів / лідів
- Ініціювати click-to-call
- Читати історію SMS

**Менеджер** (`sales_team.group_sale_manager`):

- Переглядати всі дзвінки незалежно від призначення
- Масовий імпорт дзвінків
- Перепризначення дзвінків іншим користувачам

**Адмін налаштувань**:

- Налаштовувати облікові дані Zadarma
- Прив'язувати внутрішні номери до користувачів
- Вмикати/вимикати webhook-інтеграцію

---

## Дорожня карта — Міграція на адаптер-патерн

Цей модуль буде **рефакторений за adapter pattern** (дивіться [ADR-003](https://github.com/VladSh77/fayna-digital-docs/blob/main/adr/ADR-003-adapter-pattern.md)):

```
Майбутній стан:
  fayna_telephony_base (абстрактно: модель дзвінка, контракт провайдера)
    ├── fayna_telephony_zadarma  (цей модуль, перейменування)
    ├── fayna_telephony_binotel  (майбутнє)
    ├── fayna_telephony_ringostat (майбутнє)
    └── fayna_telephony_kyivstar (майбутнє)
```

Тригер для рефакторингу: коли клієнт запросить інший провайдер. Зараз не блокує.

---

## Екосистема модулів

| Суміжний модуль | Роль |
|----------------|------|
| [fayna-sendpulse-odoo](https://github.com/VladSh77/fayna-sendpulse-odoo) | Суміжний месенджер (обидва потрапляють до Odoo CRM) |
| [omnichannel-bridge](https://github.com/VladSh77/omnichannel-bridge) | Omnichannel-агрегатор (голос поки окремий канал, не через міст) |
| [campscout-management](https://github.com/VladSh77/campscout-management) | Використовує для вхідних sales-дзвінків CampScout |

Документація архітектури: [fayna-digital-docs](https://github.com/VladSh77/fayna-digital-docs) (приватне).

---

## Ліцензія

LGPL-3 — дивіться [LICENSE](LICENSE)

---

*Розроблено [Fayna Digital](https://www.fayna.agency) · Volodymyr Shevchenko*
