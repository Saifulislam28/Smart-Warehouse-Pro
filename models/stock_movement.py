from odoo import fields,models,api,_
from odoo.exceptions import ValidationError

class StockPicking(models.Model):
    _inherit = 'stock.picking'

    quality_check_status = fields.Selection([

        ('pending','Pending'),
        ('passed','Passed'),
        ('failed','Failed'),
    ], string="Quality Status",default="pending",tracking=True)

    destination_zone_id = fields.Many2one('smart.warehouse.zone',string="Target Zone",domain=[('is_maintenance_mode','=',False)])

    inspector_id  = fields.Many2one('res.users',string="Quality Inspector") 

    def action_pass_quality(self):
        self.write({'quality_check_status':'passed'})

    def action_fail_quality(self):
        self.write({'quality_check_status':'failed'})

    def button_validate(self):
        for res in self:
            if res.picking_type_code == 'incoming' and res.quality_check_status == 'failed':
                raise ValidationError(_("Quality check failed! You cannot validate this receipt."))
            if res.picking_type_code == 'incoming' and res.quality_check_status == 'pending':
                raise ValidationError(_("Please complete the Quality Check before validation."))
        return super(StockPicking,self).button_validate()


    def action_suggest_zone(self):
        for picking in self:
            if picking.picking_type_code == 'incoming':

                if not picking.move_ids:
                    raise ValidationError("First Add the Product. How do I suggest a zone for empty transfer?")

                product = picking.move_ids[0].product_id

                if not product.storage_type:
                    raise ValidationError(f"Product '{product.name}' par koi Storage Type set nahi hai.")

                zones = self.env['smart.warehouse.zone'].search([
                    ('zone_type','=',product.storage_type),
                    ('is_maintenance_mode','=',False)
                ])

                available_zones = zones.filtered(lambda z: z.occupied_percent < 100)

                best_zone = False

                if available_zones:
                    best_zone = available_zones.sorted(key=lambda z: z.occupied_percent)[0]

                    for move in picking.move_ids:
                        move.location_dest_id = best_zone.location_id.id

                        message = f"Smart Move! All items assigned to {best_zone.name}. " \
                          f"Capacity was {best_zone.occupied_percent}%."

                    return {
                        'type':'ir.actions.client',
                        'tag':'display_notification',
                        'params': {
                            'title':'Auto-Assignment Success',
                            'message':message,
                            'sticky':False,
                            'type':'success',
                        }
                    }
                
                else:
                    raise ValidationError("All zones are full! No spaces are empty.")
                

    @api.onchange('destination_zone_id')
    def _onchange_destination_zone(self):
        if self.destination_zone_id:
            for move in self.move_ids:
                move.location_dest_id = self.destination_zone_id.location_id.id


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env['smart.warehouse.zone'].search([
            ('location_id', 'in', records.mapped('location_id').ids)
        ]).modified(['current_stock']) 
        return records

    def write(self, vals):
        res = super().write(vals)
        if any(field in vals for field in ['quantity', 'location_id']):
            zones = self.env['smart.warehouse.zone'].sudo().search([
                ('location_id', 'in', self.mapped('location_id').ids)
            ])
            if zones:
                zones.modified(['current_stock', 'occupied_percent'])
                zones._compute_current_stock() 
        return res
    


class StockMove(models.Model):
    _inherit = "stock.move"

    def write(self, vals):
        res = super().write(vals)
        if any(field in vals for field in ['state', 'product_uom_qty', 'location_dest_id']):
            zones = self.env['smart.warehouse.zone'].sudo().search([
                ('location_id', 'in', self.mapped('location_dest_id').ids)
            ])
            zones.modified(['reserved_stock', 'total_expected_percent'])
        return res
    

class ProductTemplate(models.Model):
    _inherit = "product.template"

    storage_type = fields.Selection([

        ('standard','Standard'),
        ('cold','Cold Storage'),
        ('hazardous','Hazardous'),
        ('fragile','Fragile Area'),
    ], string="Required Storage",default="standard")

    expiry_date = fields.Date(string="Expiry Date",help="Write the product expiration date here.")