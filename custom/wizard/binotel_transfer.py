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
        HOST = 'https://api.binotel.com/api/4.0/'
        calls = requests.post(HOST + 'stats/online-calls.json', json=body)
        calls = calls.json()
        if calls['status'] == 'success':
            if calls['callDetails']:
                calls_id = calls['callDetails']
                for value in calls_id.values():
                    if value.get('externalNumber') and value.get('generalCallID'):
                        if value['externalNumber'] == number:
                            print(value['generalCallID'])
                            return value['generalCallID']
        return False

    def transfer_call(self, key, secret, call_id, number):
        body = {'key': key, 'secret': secret, 'generalCallID': call_id, 'externalNumber': number}
        HOST = 'https://api.binotel.com/api/4.0/'
        calls = requests.post(HOST + 'calls/attended-call-transfer.json', json=body)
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
