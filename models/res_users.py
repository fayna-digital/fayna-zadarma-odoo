from odoo import api, fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    # Deprecated single-extension field. Migration moves its value to a
    # res.users.zadarma.extension row (is_primary=True). Kept read-only for
    # one release to ease rollback; webhook/import no longer read it.
    zadarma_internal_number = fields.Char(
        string='Zadarma SIP ID (deprecated)',
        help='Застаріле — використовуйте вкладку «Zadarma Integration» з кількома ext-нами.',
    )

    zadarma_extension_ids = fields.One2many(
        'res.users.zadarma.extension', 'user_id', string='Zadarma SIP розширення'
    )
    zadarma_primary_extension = fields.Char(
        string='Основний ext (Zadarma)',
        compute='_compute_zadarma_primary_extension',
        store=True,
        help='Використовується для click-to-call із Odoo. Обчислюється з первинного активного розширення.',
    )

    @api.depends(
        'zadarma_extension_ids.is_primary',
        'zadarma_extension_ids.internal',
        'zadarma_extension_ids.active',
    )
    def _compute_zadarma_primary_extension(self):
        for u in self:
            active_ext = u.zadarma_extension_ids.filtered('active')
            primary = active_ext.filtered('is_primary')[:1] or active_ext[:1]
            u.zadarma_primary_extension = primary.internal if primary else False
