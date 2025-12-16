from odoo import models, fields, api

class ImportJobLine(models.Model):
    _name = 'import.job.line'
    _description = 'Detail Barang Job Order'
    _order = 'sequence, id'

    sequence = fields.Integer(string='Sequence', default=10)
    job_id = fields.Many2one('import.job', required=True, ondelete='cascade')
    
    # --- DATA BARANG ---
    product_id = fields.Many2one('import.product', string='Produk', required=True)
    hs_code = fields.Char(related='product_id.hs_code', string='HS Code', readonly=False, store=True)
    description = fields.Char(related='product_id.name', string='Uraian Barang', readonly=False, store=True)
    brand = fields.Char(related='product_id.brand', string='Merk/Brand', readonly=False, store=True)
    
    # --- [NEW] KUANTITAS GANDA (DUAL UOM) ---
    
    # 1. Qty Utama (Untuk Stok Gudang / Laporan Ceisa)
    # Biasanya diisi dengan Qty Ceisa / Netto dari Planning
    qty = fields.Float('Qty Fisik (Gudang)', required=True, default=1.0, 
                       help="Satuan Stok Utama (misal: Kg/Pcs)")
    uom_id = fields.Many2one('import.reference', string='Satuan Fisik', 
                             domain=[('category', '=', 'uom')], required=True)
    
    # 2. Qty Referensi (Sesuai Invoice Beli)
    # Biar orang gudang tahu "Ooh ini tuh aslinya 100 Roll"
    qty_invoice = fields.Float('Qty Invoice', help="Jumlah sesuai pembelian")
    uom_invoice_id = fields.Many2one('import.reference', string='Satuan Invoice', 
                                     domain=[('category', '=', 'uom')])

    # --- HARGA ---
    price_unit = fields.Float('Harga Satuan')
    cif_amount = fields.Float('Total CIF', compute='_compute_cif', store=True)
    
    # --- FISIK (BERAT & VOLUME) ---
    netto = fields.Float('Netto (Kg)', required=True)
    bruto = fields.Float('Bruto (Kg)')
    volume = fields.Float('Volume/Pcs (m3)')
    total_volume = fields.Float('Total Vol (m3)', compute='_compute_volume', store=True)

    # --- KEMASAN ---
    packaging_id = fields.Many2one('import.reference', string='Jenis Kemasan', domain=[('category', '=', 'packaging')])
    packaging_qty = fields.Integer('Jml Kemasan')

    # --- TRACEABILITY ---
    origin_line_id = fields.Many2one('import.job.line', string='Asal Barang (BC 1.6)')

    # --- LOGIC ---
    @api.depends('qty', 'price_unit')
    def _compute_cif(self):
        for rec in self:
            rec.cif_amount = rec.qty * rec.price_unit

    @api.depends('qty', 'volume')
    def _compute_volume(self):
        for rec in self:
            rec.total_volume = rec.qty * rec.volume

    @api.onchange('product_id')
    def _onchange_product(self):
        if self.product_id:
            # Default tarik satuan stok
            self.uom_id = self.product_id.uom_id
            self.price_unit = self.product_id.price_estim