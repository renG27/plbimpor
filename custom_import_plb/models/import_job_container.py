from odoo import models, fields, api

class ImportJobContainer(models.Model):
    _name = 'import.job.container'
    _description = 'Data Kontainer Job'
    _rec_name = 'container_no'
    
    job_id = fields.Many2one('import.job', required=True, ondelete='cascade')
    
    # --- DATA UTAMA ---
    container_no = fields.Char('Nomor Kontainer', required=True, help="Format standar: 4 Huruf + 7 Angka (misal: TCLU1234567)")
    
    # CRITICAL: Seal Number wajib ada untuk BC
    seal_no = fields.Char('Nomor Segel (Seal)', required=True, help="Wajib diisi untuk pelaporan BC")
    
    # --- SPESIFIKASI ---
    # Ukuran: 20ft, 40ft, 45ft
    size_id = fields.Many2one('import.reference', string='Ukuran', 
                              domain=[('category','=','container')], required=True) 
    
    # Tipe: GP, HC, RF (Reefer), OT (Open Top)
    # Note: Pastikan di Master Reference ada kategori 'container_type' atau pakai 'container' juga gpp asal datanya rapi
    type_id = fields.Many2one('import.reference', string='Tipe', 
                              domain=[('category','=','container')])
    
    # --- LOGISTIK ---
    stuffing_date = fields.Date('Tgl Stuffing')
    gate_in_date = fields.Date('Tgl Gate In (Depo)', help="Tanggal masuk ke depo/pelabuhan")
    
    # --- LOGIC UX ---
    @api.onchange('container_no')
    def _onchange_container_no(self):
        """ Otomatis Huruf Besar saat ketik nomor kontainer """
        if self.container_no:
            self.container_no = self.container_no.upper().strip()