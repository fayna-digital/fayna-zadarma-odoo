# Fayna Zadarma Telephony — CLAUDE.md

> 🚫 **#4ZONES — НІКОЛИ не працювати напряму на сервері.** Локально → GitHub (push) → staging → prod (pull). Жодних правок файлів/скриптів на сервері. Git — єдине джерело правди. ([[meta/golden-rules-developer]] #3)
> **Що** будуємо → [docs/TZ.md](docs/TZ.md) (6 областей за REPO_STANDARD).

## Призначення

Інтеграція хмарної АТС Zadarma з Odoo 17 CRM (CampScout). Автологування дзвінків, MP3-записи у chatter, click-to-call, SMS, auto-lead при пропущеному дзвінку.

**Версія:** `17.0.1.14.0` | Odoo 17 Community + Enterprise

## Ключові файли

| Файл | Що робить |
|------|-----------|
| `controllers/webhook.py` | Отримує POST від Zadarma, верифікує HMAC, диспетчеризує події |
| `models/zadarma_call.py` | Модель `zadarma.call` — головний запис дзвінка |
| `models/crm_lead.py` | Auto-create lead при missed/answered від невідомого номера |
| `models/res_users.py` | Extension mapping internal ext → `res.users` |
| `models/partner_lead_ext.py` | Кнопка click-to-call на партнері |
| `models/zadarma_import.py` | Bulk-import CSV з порталу Zadarma |
| `hooks.py` | `post_init_hook` — деактивує дублюючі кнопки binotel_connect на формі партнера (webhook НЕ реєструє) |

## Deploy flow

```bash
# Mac → GitHub → SSH pull на сервер
git push origin main
ssh prod 'cd /opt/odoo/addons/zadarma-odoo && git pull && sudo systemctl restart odoo'

# Або через Makefile (якщо є)
# НІКОЛИ не деплоїти через scp до контейнера — docker cp не потрібен тут
```

**Webhook URL** (реєструється **вручну** в панелі Zadarma → Integrations → External systems → Webhooks; НЕ автоматично):
`https://campscout.eu/zadarma/webhook`

**HMAC:** Zadarma шле підпис у `X-Zadarma-Hmac-Sha1` або `Signature` — webhook.py перевіряє обидва.

## Відомі баги

### ✅ Bug Д — calltype filter (FIXED 17.0.1.7.1)
Прибрано `calltype='callback_leg2'` filter у NOTIFY_OUT_END. Верифіковано: 347/347 подій мають `calltype='normal'`.

### ✅ Bug (recording в chatter) (FIXED 17.0.1.12.0)
`_process_notify_record` тепер постить «📎 Запис розмови» в чатер ліда/партнера після завантаження MP3.

### ✅ Bug G — merge lead обнуляє lead_id (FIXED 17.0.1.13.0)
При злитті лідів `zadarma.call.lead_id` → NULL (ondelete='set null').
**Fix:** Override `crm.lead.merge_opportunity` у `crm_lead.py` → перед `super()` переносимо `zadarma.call` записи на winner lead.

### ✅ Multi-ext mapping (FIXED — дані в БД, код з 17.0.1.8.0)
Volodymyr: 100 (primary) + 103 Mobile | Anhelina: 105 (primary) + 104 Mobile | Iryna: 102 | Юрій: 101.
Модель `res.users.zadarma.extension`, `_find_user_for_sip` шукає через неї. Верифіковано на проді 2026-06-07.

### 🔲 Inbound recordings (ВІДКРИТИЙ — панельне налаштування)
825 вхідних, 809 без MP3. З них answered=215, has_rec=16 (7%).
**Діагноз 2026-06-07:** Zadarma НЕ надсилає NOTIFY_RECORD для вхідних (`in_...`). Всі NOTIFY_RECORD у логах — `out_...` (outbound). Код обробляє правильно, проблема в Zadarma панелі.
**Дія (в Zadarma панелі, не в коді):**
1. My PBX → Internal numbers → ext 100-105 → «Call recording» = увімкнути
2. My PBX → Virtual numbers → DID +48623100626 + +380 → «Record all calls» = Yes
Після цього NOTIFY_RECORD надійде з `in_...` і збережеться автоматично.
**Окремо:** підпис HMAC MISMATCH на кожному NOTIFY_RECORD — WARNING mode, не блокує. Outbound записи зберігаються попри це.

## Архітектурні деталі

- `calltype` filter: Zadarma шле `callback`, `callback_leg2`, `incoming`, `outgoing` — не всі документовані
- Fallback assignee при пропущеному: `yakovy1971@gmail.com` (константа у webhook.py)
- Extensions map: DID +48 → PL менеджери; DID +380 → UA менеджери
- CallerID switch: +48623100626, extension-map: 100-105

## Тестування

```bash
# Перед будь-яким деплоєм: перевірити webhook
curl -X POST https://campscout.eu/zadarma/webhook \
  -H "Content-Type: application/json" \
  -d '{"event":"NOTIFY_START","call_id":"test123","caller_id":"48500000000"}'

# Юніт-тести (якщо є)
cd zadarma-odoo && python -m pytest tests/ -v
```

## Coding conventions

- HMAC: завжди перевіряти обидва заголовки (legacy + new Zadarma API)
- SQL: `UNIQUE(call_id)` — dedup між webhook та import; не дублювати перевірку в Python
- Phone normalization: завжди через `kw_phone_cleaned` (не сирий рядок)
- `_logger = logging.getLogger(__name__)` — логувати все підозріле як WARNING

## Hill-climbing для webhook debugging

Agent отримує payload → тестує проти live endpoint → дивиться лог → фіксує → повторює.
Метрика: `zadarma.call` створений і `lead_id` заповнений. Verifier: `SELECT id,lead_id FROM zadarma_call WHERE call_id='test'`.
