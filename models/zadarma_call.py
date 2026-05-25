import base64
import hashlib
import hmac
import logging
import time
from urllib.parse import urlencode

import requests
from odoo import api, fields, models

_logger = logging.getLogger(__name__)

# Zadarma API rate limit (docs: zadarma.com/en/support/api/#api_limits):
# 100 req/min account-wide. Rate-limit can return EITHER HTTP 429 OR HTTP 200
# with body `{"status":"error","message":"... rate limit ..."}` — observed on
# prod 2026-05-25 ("You exceeded the rate limit by User Limits" at 200).
_RATE_LIMIT_MSG = 'rate limit'
_API_CALL_SPACING = 1.0  # seconds between calls in batch loops (60/min < 100/min cap)
_API_MAX_RETRIES = 3
_API_BACKOFF = (1, 2, 4, 8, 16, 30)  # exp-backoff seconds per retry attempt

# Whitelist of Zadarma `disposition` values seen in production (1201 records,
# 2026-05-25). Selection field on `zadarma.call.status` accepts only these
# keys — any unknown value (e.g. future Zadarma additions like 'voicemail')
# will be logged and stored as `failed` to avoid ValueError on write.
_STATUS_WHITELIST = frozenset({'answered', 'no answer', 'cancel', 'call failed', 'busy', 'failed'})
_STATUS_FALLBACK = 'failed'


def _is_zadarma_rate_limited(status_code, body):
    if status_code == 429:
        return True
    if isinstance(body, dict) and body.get('status') == 'error':
        return _RATE_LIMIT_MSG in (body.get('message') or '').lower()
    return False


class ZadarmaCall(models.Model):
    _name = 'zadarma.call'
    _description = 'Zadarma Call'
    _order = 'date_start desc'

    name = fields.Char(string='Заголовок', compute='_compute_name', store=True)
    call_id = fields.Char(string='Call ID', index=True, readonly=True)
    date_start = fields.Datetime(string='Дата початку', readonly=True)
    phone_number = fields.Char(string='Номер телефону', index=True, readonly=True)
    direction = fields.Selection(
        [('inbound', 'Вхідний'), ('outbound', 'Вихідний')], string='Тип', readonly=True
    )
    duration = fields.Integer(string='Тривалість (сек)', readonly=True)
    duration_display = fields.Char(
        string='Тривалість', compute='_compute_duration_display', store=True
    )
    status = fields.Selection(
        [
            ('answered', 'Відповів'),
            ('no answer', 'Без відповіді'),
            ('cancel', 'Скасовано'),
            ('call failed', "Помилка з'єднання"),
            ('busy', 'Зайнято'),
            ('failed', 'Невдалий'),
        ],
        string='Статус',
        readonly=True,
    )
    partner_id = fields.Many2one('res.partner', string='Контакт', readonly=True)
    lead_id = fields.Many2one('crm.lead', string='Лід', readonly=True)
    user_id = fields.Many2one('res.users', string='Відповідальний', readonly=True)
    recording_url = fields.Char(string='Запис розмови', readonly=True)

    @api.depends('phone_number', 'date_start')
    def _compute_name(self):
        for record in self:
            date_str = record.date_start.strftime('%Y-%m-%d %H:%M') if record.date_start else 'Н/Д'
            record.name = f'Дзвінок {record.phone_number} ({date_str})'

    @api.depends('duration')
    def _compute_duration_display(self):
        for r in self:
            s = max(int(r.duration or 0), 0)
            h, rem = divmod(s, 3600)
            m, sec = divmod(rem, 60)
            r.duration_display = f'{h:d}:{m:02d}:{sec:02d}' if h else f'{m:02d}:{sec:02d}'

    @api.model
    def _normalize_status(self, raw):
        """Normalize Zadarma `disposition` value to whitelisted Selection key.

        Гарантує що value завжди можна записати у Selection-поле `status`
        без ValueError. Якщо API повертає новий невідомий статус — пишемо
        у лог warning + fallback на 'failed' (зберігаємо інформацію про
        дзвінок, не блокуємо webhook/import).

        :param raw: сирий рядок з Zadarma API (може бути None/'' /невідомий)
        :return: ключ Selection або False (для null)
        """
        if not raw:
            return False
        normalized = str(raw).strip().lower()
        if normalized in _STATUS_WHITELIST:
            return normalized
        _logger.warning(
            'Zadarma: unknown disposition value %r — falling back to %r. '
            'Add to _STATUS_WHITELIST in zadarma_call.py if it is a valid status.',
            raw,
            _STATUS_FALLBACK,
        )
        return _STATUS_FALLBACK

    @api.model
    def _find_user_for_sip(self, sip):
        """Resolve SIP extension number to owning res.users via the multi-ext
        mapping table. Shared by webhook + import."""
        if not sip:
            return self.env['res.users'].sudo().browse()
        ext = (
            self.env['res.users.zadarma.extension']
            .sudo()
            .search([('internal', '=', str(sip).strip()), ('active', '=', True)], limit=1)
        )
        return ext.user_id if ext else self.env['res.users'].sudo().browse()

    @api.model
    def _find_existing_lead(self, partner, norm_phone):
        """Find one open lead/opportunity by partner or phone-suffix. Shared between webhook + import."""
        lead_model = self.env['crm.lead'].sudo()
        if partner:
            lead = lead_model.search(
                [
                    ('partner_id', '=', partner.id),
                    ('type', 'in', ('lead', 'opportunity')),
                    ('probability', '<', 100),
                ],
                limit=1,
            )
            if lead:
                return lead
        if norm_phone:
            suffix = norm_phone[-9:]
            lead = lead_model.search(
                [
                    ('phone', 'ilike', suffix),
                    ('type', 'in', ('lead', 'opportunity')),
                    ('probability', '<', 100),
                ],
                order='create_date desc',
                limit=1,
            )
            if lead:
                return lead
        return lead_model.browse()

    # --- Recording helpers -------------------------------------------------
    # Verified on prod 2026-05-25: `/v1/pbx/record/request/` accepts `call_id`
    # alone (statistics format `<unix>.<id>`); `pbx_call_id` is optional.
    # Response uses `link` (single) for call_id-only or `links` (array) for
    # both/pbx_call_id-only — handle both.

    @api.model
    def _zadarma_fetch_recording_url(self, call_id, pbx_call_id=None):
        company = self.env['res.company'].sudo().search([('zadarma_api_key', '!=', False)], limit=1)
        if not company:
            _logger.warning('Zadarma: no company with API credentials found')
            return None
        key, secret = company.zadarma_api_key, company.zadarma_api_secret
        if not key or not secret:
            _logger.warning('Zadarma: API key/secret missing on company %s', company.name)
            return None
        method = '/v1/pbx/record/request/'
        params = {'call_id': call_id}
        if pbx_call_id:
            params['pbx_call_id'] = pbx_call_id
        qs = urlencode(sorted(params.items()))
        md5 = hashlib.md5(qs.encode()).hexdigest()  # noqa: S324 Zadarma API signature
        sign_str = method + qs + md5
        sig = base64.b64encode(
            hmac.new(secret.encode(), sign_str.encode(), hashlib.sha1).hexdigest().encode()
        ).decode()
        url = f'https://api.zadarma.com{method}?{qs}'
        headers = {'Authorization': f'{key}:{sig}'}
        for attempt in range(_API_MAX_RETRIES + 1):
            try:
                resp = requests.get(url, headers=headers, timeout=10)
                data = resp.json() if 'json' in resp.headers.get('content-type', '') else {}
            except Exception as e:
                _logger.error('Zadarma: HTTP error for %s: %s', call_id, e)
                return None
            if _is_zadarma_rate_limited(resp.status_code, data):
                sleep_s = _API_BACKOFF[min(attempt, len(_API_BACKOFF) - 1)]
                _logger.warning(
                    'Zadarma rate-limit hit (attempt %s/%s) for %s — sleep %ss',
                    attempt + 1,
                    _API_MAX_RETRIES + 1,
                    call_id,
                    sleep_s,
                )
                time.sleep(sleep_s)
                continue
            if data.get('status') != 'success':
                _logger.info(
                    'Zadarma: record/request non-success for %s: %s',
                    call_id,
                    data.get('message'),
                )
                return None
            links = data.get('links') or []
            return links[0] if links else data.get('link')
        _logger.warning('Zadarma: gave up on %s after %s retries', call_id, _API_MAX_RETRIES)
        return None

    def _zadarma_download_recording(self, temp_url):
        """Download MP3 from temp Zadarma URL into ir.attachment, return permanent URL."""
        self.ensure_one()
        if not temp_url:
            return None
        # Reuse existing attachment if any
        existing = (
            self.env['ir.attachment']
            .sudo()
            .search(
                [
                    ('res_model', '=', self._name),
                    ('res_id', '=', self.id),
                    ('mimetype', '=', 'audio/mpeg'),
                ],
                limit=1,
            )
        )
        if existing:
            return f'/web/content/{existing.id}?download=true'
        try:
            resp = requests.get(temp_url, timeout=60)
            resp.raise_for_status()
        except Exception as e:
            _logger.error('Zadarma: download MP3 failed for call %s: %s', self.id, e)
            return temp_url  # fallback to temp URL
        attachment = (
            self.env['ir.attachment']
            .sudo()
            .create(
                {
                    'name': f'call_{self.call_id or self.id}.mp3',
                    'datas': base64.b64encode(resp.content).decode(),
                    'res_model': self._name,
                    'res_id': self.id,
                    'mimetype': 'audio/mpeg',
                }
            )
        )
        _logger.info(
            'Zadarma: Downloaded recording for call %s (id=%s, %d bytes)',
            self.call_id,
            self.id,
            len(resp.content),
        )
        return f'/web/content/{attachment.id}?download=true'

    def action_recover_recording(self):
        """Manual button: re-attempt recording fetch for selected calls.

        Paces ~1 req/sec to stay under Zadarma's 100 req/min global rate-limit.
        Each fetch also retries internally on rate-limit response (see
        _zadarma_fetch_recording_url).
        """
        recovered = 0
        pending = [
            c
            for c in self
            if c.call_id and not (c.recording_url and c.recording_url.startswith('/web/content/'))
        ]
        for idx, call in enumerate(pending):
            temp_url = self._zadarma_fetch_recording_url(call.call_id)
            if temp_url:
                permanent = call._zadarma_download_recording(temp_url)
                if permanent:
                    call.sudo().write({'recording_url': permanent})
                    recovered += 1
            if idx + 1 < len(pending):
                time.sleep(_API_CALL_SPACING)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Zadarma',
                'message': f'Відновлено записів: {recovered} з {len(self)}',
                'sticky': False,
            },
        }

    @api.model
    def cron_recover_missing_recordings(self, days=60, limit=100):
        """Scheduled: fetch recordings for answered calls that have no MP3 yet."""
        from datetime import datetime, timedelta

        cutoff = datetime.now() - timedelta(days=days)
        candidates = self.sudo().search(
            [
                ('recording_url', 'in', [False, '']),
                ('status', '=', 'answered'),
                ('duration', '>', 0),
                ('date_start', '>=', cutoff),
                ('call_id', '!=', False),
            ],
            order='date_start desc',
            limit=limit,
        )
        _logger.info('Zadarma cron: %d candidates for recording recovery', len(candidates))
        candidates.action_recover_recording()
