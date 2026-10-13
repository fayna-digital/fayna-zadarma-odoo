import datetime
import json
import logging

import requests
from odoo import _, http
from odoo.http import request

_logger = logging.getLogger(__name__)


class Binotel(http.Controller):
    @http.route('/binotel_integration', auth='public', methods=['POST'], type='http', csrf=False)
    def bino(self, **kwargs):
        _logger.info(kwargs)

        # BonSens
        request.env['binotel.log'].save_to_log('incoming', '', kwargs)
        # BonSens

        if kwargs.get('requestType') == 'apiCallSettings':
            _logger.info('Binotel --- In Progress')

            if kwargs.get('externalNumber'):
                number = kwargs['externalNumber']
                # BonSens
                if 'kw_phone_cleaned' in request.env['res.partner']._fields:
                    contact = (
                        request.env['res.partner']
                        .sudo()
                        .search([('kw_phone_cleaned', 'like', number)], order='id', limit=1)
                    )
                else:
                    contact = (
                        request.env['res.partner']
                        .sudo()
                        .search([('phone', '=', number)], order='id', limit=1)
                    )
                # BonSens
                if not contact:
                    contact = (
                        request.env['res.partner'].sudo().create({'name': number, 'phone': number})
                    )
                company_id = False
                if kwargs.get('companyID'):
                    company_id = (
                        request.env['res.company']
                        .sudo()
                        .search([('binotel_company_id', '=', kwargs['companyID'])])
                    )
                call_type = False
                if kwargs.get('callType'):
                    if kwargs['callType'] == '1':
                        call_type = 'outgoing'
                    else:
                        call_type = 'incoming'

                # BonSens
                # stage_id = request.env['binotel.stage'].sudo().search([('name', '=', 'In Progress')])
                stage_id = (
                    request.env['binotel.stage'].sudo().search([('dev_name', '=', 'in_progress')])
                )
                # BonSens

                employee_id = False
                if kwargs.get('internalNumber'):
                    employee = (
                        request.env['hr.employee']
                        .sudo()
                        .search([('mobile_phone', '=', kwargs['internalNumber'])])
                    )
                    employee_id = employee.id

                request.env['binotel.integration'].sudo().create(
                    {
                        # BonSens
                        'kw_phone_cleaned': self.kw_clean_digit_only(contact.phone),
                        # BonSens
                        'contact_id': contact.id,
                        'company_id': company_id.id,
                        'stage_id': stage_id.id,
                        'call_start_info': kwargs,
                        'number_employee': kwargs.get('pbxNumber'),
                        'call_type': call_type,
                        'employee_id': employee_id,
                    }
                )

                link_to_crm_url = ''
                model = 'res.partner'
                web_base_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url')
                if contact:
                    link_to_crm_url = (
                        f'{web_base_url}/web#id={contact.id}&model={model}&view_type=form'
                    )

                response_data = {
                    'customerData': {
                        'name': contact.name if contact else '',
                        'linkToCrmUrl': link_to_crm_url,
                        'assignedToEmployeeEmail': contact.user_id.email if contact.user_id else '',
                    }
                }
                return json.dumps(response_data)

        elif kwargs.get('requestType') == 'apiCallCompleted':
            number = kwargs.get('callDetails[externalNumber]')

            # BonSens
            if 'kw_phone_cleaned' in request.env['res.partner']._fields:
                chat = (
                    request.env['binotel.integration']
                    .sudo()
                    .search([('kw_phone_cleaned', 'like', number)])
                )
            else:
                chat = request.env['binotel.integration'].sudo().search([('phone', '=', number)])
            # BonSens

            if not chat:
                _logger.info('Binotel --- not Ok')
                return json.dumps({'status': 'success'})

            chat_list = [rec.id for rec in chat]
            chat_list.sort()
            chat = request.env['binotel.integration'].sudo().search([('id', '=', chat_list[-1])])

            if kwargs.get('callDetails[historyData][0][disposition]') == 'ANSWER':
                # BonSens
                # stage_id = request.env['binotel.stage'].sudo().search([('name', '=', 'Done')])
                stage_id = request.env['binotel.stage'].sudo().search([('dev_name', '=', 'done')])
                # BonSens

                if kwargs.get('callDetails[internalNumber]'):
                    employee = (
                        request.env['hr.employee']
                        .sudo()
                        .search([('mobile_phone', '=', kwargs['callDetails[internalNumber]'])])
                    )
                    chat.write({'employee_id': employee.id})
                chat.write(
                    {
                        'stage_id': stage_id.id,
                        'call_end_info': kwargs,
                        'wait_time': self.time_float(kwargs.get('callDetails[waitsec]')),
                        'call_id': kwargs.get('callDetails[generalCallID]'),
                        'call_time': self.time_float(kwargs.get('callDetails[billsec]')),
                        'call_start_date': datetime.datetime.fromtimestamp(
                            int(kwargs.get('callDetails[startTime]'))
                        ),
                        'number_employee': kwargs.get('callDetails[pbxNumberData][number]'),
                    }
                )

                # BonSens
                binotel_add_leads_condition = (
                    request.env['ir.config_parameter']
                    .sudo()
                    .get_param('binotel_connect.add_leads_condition', 'on_audio_received')
                )

                if binotel_add_leads_condition == 'on_call_end':
                    binotel_source_id = (
                        request.env['ir.config_parameter']
                        .sudo()
                        .get_param('binotel_connect.utm_source')
                    )
                    binotel_lead_type = (
                        request.env['ir.config_parameter']
                        .sudo()
                        .get_param('binotel_connect.lead_type', 'lead')
                    )

                    lead = request.env['crm.lead'].create(
                        {
                            'name': _('Call with') + ' ' + chat.contact_id.name,
                            'partner_id': chat.contact_id.id,
                            'user_id': chat.id,
                            'source_id': binotel_source_id,
                            'type': binotel_lead_type,
                        }
                    )
                # BonSens
            else:
                # BonSens
                # stage_id = request.env['binotel.stage'].sudo().search([('name', '=', 'Cancel')])
                stage_id = request.env['binotel.stage'].sudo().search([('dev_name', '=', 'cancel')])
                # BonSens

                if kwargs.get('callDetails[internalNumber]'):
                    employee = (
                        request.env['hr.employee']
                        .sudo()
                        .search([('mobile_phone', '=', kwargs['callDetails[internalNumber]'])])
                    )
                    chat.write({'employee_id': employee.id})
                chat.write(
                    {
                        'stage_id': stage_id.id,
                        'call_end_info': kwargs,
                        'call_id': kwargs.get('callDetails[generalCallID]'),
                        'wait_time': self.time_float(kwargs.get('callDetails[waitsec]')),
                        'call_start_date': datetime.datetime.fromtimestamp(
                            int(kwargs.get('callDetails[startTime]'))
                        ),
                        'number_employee': kwargs.get('callDetails[pbxNumberData][number]'),
                    }
                )
            _logger.info('Binotel --- Finished')
            return json.dumps({'status': 'success'})

    def time_float(self, data):
        if data:
            first_number = float(data) // 60
            second_number = (float(data) % 60) / 60
            return first_number + second_number
        return False

    def catch_audio(self, general_call_id, key, secret):
        body = {'key': key, 'secret': secret, 'generalCallID': general_call_id}
        HOST = 'https://api.binotel.com/api/4.0/'
        calls = requests.post(HOST + 'stats/call-record.json', json=body)
        calls = calls.json()
        if calls['status'] == 'success':
            return calls['url']
        return False

    # BonSens
    def kw_clean_digit_only(self, name):
        if not isinstance(name, str):
            return name
        sym = '1234567890'
        name = ''.join([x for x in name if x.upper() in sym])
        return name

    # BonSens
