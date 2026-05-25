import logging
import re

from markupsafe import Markup
from odoo import SUPERUSER_ID, http
from odoo.http import request

_logger = logging.getLogger(__name__)

INTERNAL_NUMBER_MAX_LENGTH = 5


class ZadarmaWebhook(http.Controller):
    @http.route('/zadarma/webhook', type='http', auth='public', methods=['GET', 'POST'], csrf=False)
    def zadarma_webhook(self, **kwargs):
        params = request.params
        if request.httprequest.method == 'GET' and params.get('zd_echo'):
            return params.get('zd_echo')

        _logger.info(
            'Zadarma webhook received: event=%s, params=%s', params.get('event'), dict(params)
        )

        event = params.get('event')
        try:
            if event == 'NOTIFY_END':
                self._process_call_end(params)
            elif event == 'NOTIFY_OUT_END':
                self._process_outbound_call_end(params)
            elif event == 'NOTIFY_RECORD':
                self._process_notify_record(params)
        except Exception as e:
            _logger.error('Zadarma webhook processing error: %s', str(e))

        return 'OK'

    def _normalize_phone(self, phone):
        if not phone:
            return False
        return re.sub(r'\D', '', str(phone))

    def _find_partner(self, norm_phone):
        if not norm_phone:
            return request.env['res.partner'].sudo().browse()
        suffix = norm_phone[-9:]
        # Use kw_phone_cleaned / kw_mobile_cleaned (digits only, indexed)
        # from kw_phone_search module, with regexp fallback for unindexed rows.
        # Include archived partners (active=false) — call must link to existing
        # contact even if archived; manager gets activity to unarchive.
        request.env.cr.execute(
            """
            SELECT id, active FROM res_partner
            WHERE (
                kw_phone_cleaned LIKE %s
                OR kw_mobile_cleaned LIKE %s
                OR regexp_replace(COALESCE(phone,''), '[^0-9]', '', 'g') LIKE %s
                OR regexp_replace(COALESCE(mobile,''), '[^0-9]', '', 'g') LIKE %s
              )
            ORDER BY
                active DESC,
                (CASE WHEN name ~ '^[0-9 +().-]+$' THEN 1 ELSE 0 END) ASC,
                id ASC
            LIMIT 1
        """,
            [f'%{suffix}', f'%{suffix}', f'%{suffix}', f'%{suffix}'],
        )
        row = request.env.cr.fetchone()
        if not row:
            return request.env['res.partner'].sudo().browse()
        partner_id, is_active = row
        if not is_active:
            _logger.warning(
                'Zadarma: matched ARCHIVED partner id=%s for phone suffix %s', partner_id, suffix
            )
        return request.env['res.partner'].sudo().browse(partner_id)

    def _find_existing_lead(self, env, partner, norm_phone):
        """Delegate to shared helper on zadarma.call model."""
        return env['zadarma.call']._find_existing_lead(partner, norm_phone)

    def _find_user_by_sip(self, sip):
        return request.env['zadarma.call']._find_user_for_sip(sip)

    def _post_chatter(
        self, lead, partner, direction, phone, duration, status, recording_url=None, user=None
    ):
        direction_label = 'Вихідний' if direction == 'outbound' else 'Вхідний'
        minutes, seconds = divmod(duration, 60)
        duration_str = f'{minutes}хв {seconds}с' if minutes else f'{seconds}с'
        normalized = request.env['zadarma.call']._normalize_status(status)
        status_labels = dict(request.env['zadarma.call']._fields['status'].selection)
        status_label = status_labels.get(normalized, '—') if normalized else '—'
        body = Markup(
            '<b>📞 {direction} дзвінок</b><br/>'
            'Номер: {phone}<br/>'
            'Тривалість: {duration}<br/>'
            'Статус: {status}'
        ).format(direction=direction_label, phone=phone, duration=duration_str, status=status_label)
        if recording_url:
            body += Markup('<br/><a href="{url}">Слухати запис</a>').format(url=recording_url)
        chatter_target = lead if lead else partner
        if chatter_target:
            poster_uid = user.id if user else SUPERUSER_ID
            chatter_target.with_user(poster_uid).message_post(
                body=body, subtype_xmlid='mail.mt_note'
            )

    def _process_call_end(self, data):
        # Inbound PBX calls (NOTIFY_END)
        call_id = data.get('call_id') or data.get('pbx_call_id')
        if not call_id or not data.get('call_start'):
            _logger.warning(
                'Zadarma webhook: missing call_id/pbx_call_id or call_start. Payload: %s',
                dict(data),
            )
            return

        env = request.env
        is_outbound = (
            len(re.sub(r'\D', '', str(data.get('caller_id', '')))) <= INTERNAL_NUMBER_MAX_LENGTH
        )
        phone = data.get('called_did') if is_outbound else data.get('caller_id')
        direction = 'outbound' if is_outbound else 'inbound'
        sip = data.get('caller_id') if is_outbound else None

        norm_phone = self._normalize_phone(phone)
        if not norm_phone:
            _logger.warning(
                'Zadarma webhook: empty phone. caller_id=%s called_did=%s',
                data.get('caller_id'),
                data.get('called_did'),
            )
            return

        partner = self._find_partner(norm_phone)
        user = self._find_user_by_sip(sip) if sip else env['res.users'].sudo().browse()

        lead = self._find_existing_lead(env, partner, norm_phone)

        if not partner and not lead:
            lead = (
                env['crm.lead']
                .sudo()
                .create(
                    {
                        'name': f'Дзвінок: {phone}',
                        'contact_name': phone,
                        'phone': phone,
                    }
                )
            )

        duration = int(data.get('duration', 0))
        env['zadarma.call'].sudo().create(
            {
                'call_id': call_id,
                'date_start': data.get('call_start'),
                'phone_number': phone,
                'direction': direction,
                'duration': duration,
                'status': request.env['zadarma.call']._normalize_status(data.get('disposition')),
                'partner_id': partner.id if partner else False,
                'lead_id': lead.id if lead else False,
                'user_id': user.id if user else False,
                'recording_url': data.get('recording'),
            }
        )
        _logger.info('Zadarma: Saved %s call for %s', direction, phone)
        self._post_chatter(
            lead,
            partner,
            direction,
            phone,
            duration,
            data.get('disposition'),
            data.get('recording'),
            user=user,
        )

    def _process_outbound_call_end(self, data):
        # Outbound calls (NOTIFY_OUT_END). Verified on prod logs 2026-04-12..05-25:
        # 347/347 events have calltype='normal', not 'callback_leg2'.
        # Payload: internal=ext (always present), destination=external phone,
        # caller_id=external CallerID (NOT ext — do not use for SIP lookup).
        call_id = data.get('pbx_call_id') or data.get('call_id')
        if not call_id or not data.get('call_start'):
            return

        env = request.env

        # Skip if already saved (can arrive with NOTIFY_END too)
        if env['zadarma.call'].sudo().search([('call_id', '=', call_id)], limit=1):
            return

        phone = self._normalize_phone(data.get('destination'))
        sip = data.get('internal')
        if not phone:
            return

        partner = self._find_partner(phone)
        user = self._find_user_by_sip(sip)

        lead = self._find_existing_lead(env, partner, phone)

        duration = int(data.get('duration', 0))
        env['zadarma.call'].sudo().create(
            {
                'call_id': call_id,
                'date_start': data.get('call_start'),
                'phone_number': phone,
                'direction': 'outbound',
                'duration': duration,
                'status': request.env['zadarma.call']._normalize_status(data.get('disposition')),
                'partner_id': partner.id if partner else False,
                'lead_id': lead.id if lead else False,
                'user_id': user.id if user else False,
            }
        )
        _logger.info('Zadarma: Saved outbound call for %s by SIP %s', phone, sip)
        self._post_chatter(
            lead, partner, 'outbound', phone, duration, data.get('disposition'), user=user
        )

    def _process_notify_record(self, data):
        pbx_call_id = data.get('pbx_call_id')
        call_id_with_rec = data.get('call_id_with_rec')
        if not pbx_call_id or not call_id_with_rec:
            return
        env = request.env
        # Try webhook-format call_id first, then statistics-format (for import-created rows)
        call = env['zadarma.call'].sudo().search([('call_id', '=', pbx_call_id)], limit=1)
        if not call:
            call = env['zadarma.call'].sudo().search([('call_id', '=', call_id_with_rec)], limit=1)
        if not call:
            _logger.warning(
                'Zadarma NOTIFY_RECORD: call not found for pbx_call_id=%s call_id=%s',
                pbx_call_id,
                call_id_with_rec,
            )
            return
        temp_url = env['zadarma.call']._zadarma_fetch_recording_url(call_id_with_rec, pbx_call_id)
        if not temp_url:
            return
        permanent = call._zadarma_download_recording(temp_url)
        if permanent:
            call.sudo().write({'recording_url': permanent})
            _logger.info('Zadarma: Saved recording for call %s', pbx_call_id)
