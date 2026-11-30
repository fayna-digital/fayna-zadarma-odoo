import requests
from odoo import fields, models


class BinotelTransfer(models.TransientModel):
    _name = 'binotel.transfer'
    _description = 'Transfer call'

    phone = fields.Char('Phone')

    def button_transfer(self):
        if self._context.get('contact_id'):
            active_user = self.env['res.users'].browse(self._context.get('uid'))
            contact_id = self.env['res.partner'].search([('id', '=', self._context['contact_id'])])
            key = active_user.employee_id.company_id.binotel_key
            secret = active_user.employee_id.company_id.binotel_secret
            call_id = self.catch_phone(key, secret, contact_id.phone)
            if call_id:
                self.transfer_call(key, secret, call_id, self.phone)
            else:
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': 'Call did not transfered',
                        'message': 'Call not found',
                        'type': 'danger',
                        'sticky': False,
                    },
                }
        else:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Call did not transfered',
                    'message': 'Phone not found',
                    'type': 'danger',
                    'sticky': False,
                },
            }

    def catch_phone(self, key, secret, number):
        body = {'key': key, 'secret': secret}
        host = 'https://api.binotel.com/api/4.0/'
        calls = requests.post(host + 'stats/online-calls.json', json=body, timeout=10)
        calls = calls.json()
        if calls['status'] == 'success' and calls['callDetails']:
            calls_id = calls['callDetails']
            for value in calls_id.values():
                external_number = value.get('externalNumber')
                general_call_id = value.get('generalCallID')
                if external_number and general_call_id and external_number == number:
                    print(general_call_id)
                    return general_call_id
        return False

    def transfer_call(self, key, secret, call_id, number):
        body = {'key': key, 'secret': secret, 'generalCallID': call_id, 'externalNumber': number}
        host = 'https://api.binotel.com/api/4.0/'
        calls = requests.post(host + 'calls/attended-call-transfer.json', json=body, timeout=10)
        calls = calls.json()
        if calls['status'] == 'success':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Call transfered',
                    'message': f'with {self.name.phone}',
                    'type': 'success',
                    'sticky': False,
                },
            }
        message = ''
        if calls.get('message'):
            message = calls['message']
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Call did not transfered',
                'message': message,
                'type': 'danger',
                'sticky': False,
            },
        }
