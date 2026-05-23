from odoo import fields,models,_,api
from odoo.exceptions import ValidationError

class ZoneTransferWizard(models.TransientModel):
    _name = 'zone.transfer.wizard'
    _description = 'Transfer Stock Between Zones'

    source_zone_id = fields.Many2one('smart.warehouse.zone',string="From Zone",readonly=True)
    target_zone_id = fields.Many2one('smart.warehouse.zone',string="To Zone",readonly=True)
    current_stock = fields.Float(related='source_zone_id.current_stock',string="Available Stock")
    product_id = fields.Many2one('product.product', string="Product", required=True)

    transfer_qty = fields.Float(string="Quantity to Move", required=True)



    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            pass


    def action_confirm_transfer(self):
        self.ensure_one()

        limit = self.current_stock * 0.50

        if self.product_id.storage_type != self.target_zone_id.zone_type:
            raise ValidationError(_("Security Breach! Product '%s' requires %s storage, "
            "but Zone '%s' is for %s storage.")%(
                
                self.product_id.name,
                self.product_id.storage_type.upper(),
                self.target_zone_id.name,
                self.target_zone_id.zone_type.upper()
            ))

        if self.transfer_qty > limit:
            raise ValidationError(_("Safety Alert: You cannot move more than 50% of the current stock (Max: %s)") % limit)
        
        if self.transfer_qty <= 0:
            raise ValidationError(_("Please enter a valid quantity greater than 0."))
                
        self.env['stock.quant']._update_available_quantity(
            self.product_id, 
            self.source_zone_id.location_id,
            -self.transfer_qty
        )

        self.env['stock.quant']._update_available_quantity(
            self.product_id,
            self.target_zone_id.location_id,
            self.transfer_qty
        )
        
        return {
            'effect': {
                'fadeout': 'slow',
                'message': f"Congratulations! {self.transfer_qty} units of {self.product_id.name} moved to {self.target_zone_id.name} successfully!",
                'type': 'rainbow_man', 
            }
        }