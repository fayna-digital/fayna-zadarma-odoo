import requests
from odoo import fields, models


class Partner(models.Model):
    _inherit = 'res.partner'

    binotel_count_string = fields.Char(compute='_compute_binotel_ticket_count', string='Calls')
    # BonSens 20.06.23
    # phone = fields.Char(required=True)
    # BonSens 20.06.23

    def _compute_binotel_ticket_count(self):
        for record in self:
            ticket_ids = self.env['binotel.integration'].search([('contact_id', '=', self.id)])
            count_active = len(
                ticket_ids.filtered(lambda ticket: ticket.stage_id.name == 'In Progress')
            )
            count = len(ticket_ids)
            record.binotel_count_string = f'{count_active} / {count}'

    def action_view_binotel_tickets(self):
        return {
            'name': self.name,
            'view_type': 'form',
            'view_mode': 'tree,form',
            'res_model': 'binotel.integration',
            'type': 'ir.actions.act_window',
            'domain': [('contact_id', '=', self.id)],
            'context': self.env.context,
        }

    def get_call(self):
        return self.binotel_make_call(self.kw_phone_cleaned)

    def get_call_mobile(self):
        return self.binotel_make_call(self.kw_mobile_cleaned)

    def binotel_make_call(self, phone_number):
        active_user = self.env['res.users'].browse(self._context.get('uid'))
        key = active_user.employee_id.company_id.binotel_key
        secret = active_user.employee_id.company_id.binotel_secret

        # BonSens
        # if key and secret and active_user.employee_id.mobile_phone and self.phone:
        if key and secret and active_user.employee_id.mobile_phone and phone_number:
            if phone_number[0:3] == '380':
                phone_to_dial = phone_number[2:]
            else:
                phone_to_dial = phone_number

            body = {
                'key': key,
                'secret': secret,
                'internalNumber': active_user.employee_id.mobile_phone,
                'externalNumber': phone_to_dial,
            }
            # body = {"key": key, "secret": secret, "internalNumber": active_user.employee_id.mobile_phone,
            #        "externalNumber": self.phone}
            # BonSens

            binotel_host = 'https://api.binotel.com/api/4.0/'
            calls = requests.post(
                binotel_host + 'calls/internal-number-to-external-number.json', json=body
            )
            calls = calls.json()
            if calls['status'] == 'success':
                # BonSens
                self.env['binotel.log'].save_to_log('outgoing', body, calls)
                # BonSens
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': 'Call started',
                        'message': f'with {self.phone}',
                        'type': 'success',
                        'sticky': False,
                    },
                }

            # BonSens
            self.env['binotel.log'].save_to_log('outgoing', body, calls)
            # BonSens
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Call did not start',
                    'message': 'Check binotel module log',
                    'type': 'danger',
                    'sticky': False,
                },
            }
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Call did not start',
                'message': 'Check settings and employee number',
                'type': 'danger',
                'sticky': False,
            },
        }
