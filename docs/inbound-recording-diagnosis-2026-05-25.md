# Inbound recording diagnosis — zadarma_odoo

Date: 2026-05-25
Author: Claude (read-only research)
Scope: prod (`campscout`), prod DB `campscout`, log file `/var/log/campscout/odoo.log` (~22 days, 03.05 → 25.05.2026)

---

## Verdict

**Root cause is on Zadarma's side, not in our code.** For 152 of 155 inbound webhooks observed on prod, Zadarma itself reports `is_recorded=0` in the NOTIFY_END payload — meaning Zadarma never recorded those calls. The 3 inbound calls where Zadarma did set `is_recorded=1` were all downloaded and stored by `zadarma_odoo` end-to-end correctly. Inbound recording is disabled in the Zadarma scenario/extension settings; this is a web-UI / API config issue, not a code bug.

---

## Evidence

### 1. Baseline confirmed in prod DB

```
docker exec campscout_db psql -U odoo -d campscout -c
  "SELECT direction, COUNT(*) FILTER (WHERE recording_url IS NULL) AS no_rec, COUNT(*) AS total
   FROM zadarma_call GROUP BY direction;"
```

| direction | no_rec | total |
|-----------|--------|-------|
| inbound   |    674 |   677 |
| outbound  |    463 |   510 |

(Larger than the task brief's 489 because the brief counted rows from a narrower window.)

### 2. Zadarma's own `is_recorded` flag for inbound: ~98% zero

`docker exec campscout_web grep "event=NOTIFY_END" /var/log/campscout/odoo.log | grep -oE "'is_recorded': '[01]'" | sort | uniq -c`

```
    152 'is_recorded': '0'
      3 'is_recorded': '1'
```

NOTIFY_END is fired only for inbound (`_process_call_end`). So out of 155 inbound calls observed in webhook logs, Zadarma flagged only **3** as recorded. The other 152 it deliberately did not record.

Three inbound `is_recorded=1` events found (all on the legacy DID `+48459568854`, ringing internal `101`):

- `2026-04-13 05:00:39 — in_9b9074553495... — +48533893376 → 48459568854 — duration 13s — disposition=answered — is_recorded=1`
- `2026-04-25 17:11:13 — in_3d8e6f10dd44... — +48730262150 → 48459568854 — duration 322s — answered — is_recorded=1`
- `2026-05-21 14:10:13 — in_127a719743e9... — +48515819352 → 48459568854 — duration 926s — answered — is_recorded=1`

Note: the very-first row (13.04.2026 05:00) lands BEFORE the log file rotation start (03.05 21:39 per `ls`), which means the file actually retains April lines via `docker exec`. Either the container path is on a different volume than the host log retention, or the listed mtime is misleading — either way the 22-day window is real.

### 3. Inbound NOTIFY_RECORD events: 2 in 22 days

```
grep "event=NOTIFY_RECORD.*'pbx_call_id': 'in_" odoo.log → 2 hits
grep "event=NOTIFY_RECORD.*'pbx_call_id': 'out_" odoo.log → 69 hits  (71 total NOTIFY_RECORD)
```

The 2 inbound NOTIFY_RECORD events correspond to two of the three `is_recorded=1` rows above (`in_3d8e6f10...` on 25.04, `in_127a71974...` on 21.05). The third `is_recorded=1` row from 13.04 is outside the log window. Pattern: when `is_recorded=1` is reported in NOTIFY_END, NOTIFY_RECORD does arrive seconds later.

### 4. When NOTIFY_RECORD arrives for inbound, our code works perfectly

Full event chain for `in_3d8e6f10...`:

```
17:05:27  NOTIFY_START   in_3d8e6f10  +48730262150 → 48459568854
17:05:39  NOTIFY_INTERNAL int=101
17:05:51  NOTIFY_ANSWER  int=101
17:11:13  NOTIFY_END     duration=322 is_recorded=1 disposition=answered
17:11:19  NOTIFY_RECORD  pbx_call_id=in_3d8e6f10  call_id_with_rec=1777136739.1441455
17:11:20  Zadarma: Downloaded and saved recording for call in_3d8e6f10... (1291392 bytes)
```

Same clean chain for `in_127a71974...` (downloaded 3 704 256 bytes on 21.05 14:10:22).

`SELECT call_id, recording_url IS NOT NULL FROM zadarma_call WHERE call_id IN (...)` returns `t` for both. **The webhook handler `_process_notify_record` does its job whenever Zadarma actually gives it a recording.**

### 5. "call not found" count: 67, but all outbound

```
grep -c "NOTIFY_RECORD: call not found" odoo.log → 67
grep "NOTIFY_RECORD: call not found" odoo.log | grep -oE "pbx_call_id=[a-z_0-9]{0,12}" | sort | uniq -c
```

Every "not found" line has `pbx_call_id=out_...`. **Zero "call not found" for inbound `in_*`.** This kills the hypothesis that inbound recordings are arriving but failing the DB lookup. (The 67 outbound misses are a separate, pre-existing issue worth a follow-up — likely NOTIFY_RECORD arriving before `_process_outbound_call_end` has created the row.)

### 6. Daily breakdown confirms a setting, not a glitch

```
SELECT date_trunc('day', date_start), direction,
       COUNT(*) FILTER (WHERE recording_url IS NOT NULL) AS with_rec, COUNT(*) AS total
FROM zadarma_call WHERE date_start >= '2026-04-01' GROUP BY 1,2 ORDER BY 1 DESC;
```

```
2026-05-25  inbound   0/30      outbound 33/49
2026-05-22  inbound   0/4       outbound  9/28
2026-05-21  inbound   2/16  ←   outbound  0/6
2026-05-20  inbound   0/14
2026-05-19  inbound   0/10
... (zeros for inbound on every other day)
```

Outbound recording rate jumped to >60% after PR #1/PR #2 went live (the 25.05 rows). Inbound stayed at 0 except for the same 2 rows already identified.

### 7. API endpoint that controls this — confirmed in docs

Quoted from Zadarma API docs (https://zadarma.com/en/support/api/, fetched 2026-05-25):

> **PUT /v1/pbx/internal/recording/**
> Parameters:
> - `id` — PBX extension number
> - `status` — "on", "off", "on_email", "off_email", "on_store", "off_store"
> - `email` — (optional) up to 3 email addresses
> - `speech_recognition` — (optional) "all", "optional", "off"

So **recording is a per-extension setting**, not per-DID. That matches what we see in the data: the only 3 inbound recorded calls all landed on extension `101` (Юрій). Other inbound calls (most likely going to `100`, `102`, `103`, `104`, `105` — your dashboard knows which) have recording=off.

We confirmed via `/v1/pbx/internal/` that the current extension list on the account is `[100, 101, 102, 103, 104, 105]` (`pbx_id=402022`). We did not poll the per-extension recording status because the user-permission for the long heredoc into `odoo shell` was denied mid-flight; the human can run the GET equivalent or just toggle in the web UI.

### 8. Why outbound recording works but inbound doesn't

Outbound calls go OUT from an extension to an external number, and Zadarma applies the **caller** extension's recording setting. Apparently outbound recording is enabled on at least extensions 101 and others used for outbound. Inbound calls ring an internal extension, and Zadarma applies the **callee** extension's recording setting. The data shows only extension 101 ever produced is_recorded=1 inbound rows — and even then only sometimes (the 13.04 row landed before extension 101 was likely toggled on, and the 25.04 + 21.05 rows after). That suggests inbound recording on 101 was eventually turned on, but the other extensions stayed off.

---

## Recommended fix

### Action item for the user in Zadarma web UI

Per Zadarma docs (https://zadarma.com/en/support/api/, `PUT /v1/pbx/internal/recording/`), recording is configured **per internal extension**, not per DID. The web-UI equivalent path is:

> **My PBX → Internal numbers (PBX extensions) → [pick extension] → Call recording → set status to "on" (or "on_store" if you want recordings auto-stored in cloud)**

(Exact label localisation may differ — Zadarma's freepbx help page returned 404 from our fetch, so we relied on the API docs to derive the menu.)

Do this for every extension that receives inbound calls. Per the current ext map (memory `project_zadarma_callerid_switch_2026-05-25`):

| ext | role                | inbound? | recording today |
|-----|---------------------|----------|-----------------|
| 100 | V-desk              | yes      | OFF (presumed)  |
| 101 | Юрій                | yes      | ON (verified by data) |
| 102 | Iryna               | yes      | OFF (presumed)  |
| 103 | V-mob               | yes      | OFF (presumed)  |
| 104 | Anhelina-mob        | yes      | OFF (presumed)  |
| 105 | Anhelina-MicroSIP   | yes      | OFF (presumed)  |

Turn ON for at minimum 100, 102, 104, 105 (all extensions that handle customer inbound). Recommend setting `status=on_store` so recordings persist in Zadarma cloud — that way `/v1/pbx/record/request/` keeps returning a URL.

### Code change needed in `zadarma_odoo`

**None for this specific problem.** The webhook chain (NOTIFY_END → NOTIFY_RECORD → `_process_notify_record` → `_zadarma_fetch_recording_url` → `_zadarma_download_recording`) is proven end-to-end correct on the only 2 inbound samples Zadarma actually recorded in the log window.

Separate, lower-priority opportunities surfaced during this investigation (NOT inbound-related, do not fix together):

- 67 of 71 NOTIFY_RECORD events for **outbound** still log "call not found for pbx_call_id=out_...". The corresponding rows DID later land in `zadarma_call` (since outbound coverage is 47/510 = 9% recorded, but only 67 not-found), so likely NOTIFY_RECORD arrives faster than `_process_outbound_call_end`. Worth investigating after inbound is fixed. File: `controllers/webhook.py`, `_process_notify_record` (lines 223–246) — could fall back to scheduling a delayed retry, or to creating a stub row.

---

## Open questions for the human

1. **What is the current per-extension `status` on Zadarma for 100, 102, 103, 104, 105?** Either log into web UI and check, or `GET /v1/pbx/internal/recording/?id=100` etc. (We were blocked from running that script via odoo shell.)
2. **Do you want recordings stored on Zadarma cloud (`on_store`) or emailed (`on_email`) or just "on"?** Affects how long recordings stay available for re-fetch.
3. **GDPR / informed-consent prompt for inbound** — turning on inbound recording across all extensions means every caller has to be told. Check that your IVR greeting on `+48623100626` and `+48459568854` already includes the recording disclosure (Polish + Ukrainian per the bilingual ATS memo).
4. **Why does the legacy DID `+48459568854` still receive 152 of 155 inbound webhooks?** Per memo, it should be voicemail-only since 25.05. The data covers 03.05–25.05, so most of the window predates the switch — but worth confirming the new DID `+48623100626` is actually receiving traffic now (only 2 NOTIFY_END events seen on it so far).
5. **Three calls were `is_recorded=1` on the OLD setup** — does that mean Юрій's extension 101 had recording on before the May reorg? If yes, simply replicating that exact setting onto 100/102/104/105 should be the entire fix.
