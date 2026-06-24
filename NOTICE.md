# NOTICE — Code Provenance & License

**© 2026 Fayna Digital (Volodymyr Shevchenko). All rights reserved.**

## Authorship
Original work authored by Fayna Digital. This is a clean-room, original
implementation — no source code copied from third-party copyleft (GPL/AGPL)
projects. AI-assisted development tooling was used under human direction;
all copyright vests in Fayna Digital (tooling holds no rights).

## License
Licensed under **OPL-1 (Odoo Proprietary License v1.0)**.
Redistribution, resale, or sublicensing without written permission from
Fayna Digital is prohibited.

## Module
**Fayna Zadarma Telephony** (`zadarma_odoo`) — integration of Zadarma cloud
PBX with Odoo 17 CRM. Provides automatic call logging, MP3 recordings in
chatter, click-to-call, SMS statistics, and missed-call lead auto-creation
for CampScout.

## Dependency hygiene
Depends only on:
- Odoo Community standard modules (`base`, `crm`, `mail`, `phone_validation`, `sms`) — LGPL-3.

**No AGPL/GPL dependencies** in the tree — proprietary licensing is therefore
unencumbered. Any new dependency MUST be license-verified before adoption.

## Data hygiene
Contains no hardcoded client-specific business records. Fallback assignee
login and SIP extension map are stored in the database, not in source files.

---
Fayna Digital · https://fayna.agency · admin@fayna.agency
