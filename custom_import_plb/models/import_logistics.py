from odoo import models, fields, api
from odoo.exceptions import ValidationError

class ImportLogistics(models.Model):
    _name = 'import.logistics'
    _description = 'Logistik Gudang PLB'
    _rec_name = 'vehicle_no'
    _order = 'date_activity desc'

    job_id = fields.Many2one('import.job', string='Job Referensi', required=True, ondelete='cascade')
    
    activity_type = fields.Selection([
        ('in', 'Gate In (Masuk)'),
        ('strip', 'Stripping/Bongkar'),
        ('stuff', 'Stuffing/Muat'),
        ('out', 'Gate Out (Keluar)'),
    ], string="Jenis Aktivitas", required=True)
    
    vehicle_no = fields.Char('No Polisi Truk', required=True)
    driver_name = fields.Char('Nama Supir')
    
    # PERBAIKAN: Link ke Tabel Kontainer Job
    # Domain memastikan user cuma bisa pilih kontainer milik Job ini
    container_id = fields.Many2one('import.job.container', string='Nomor Kontainer', 
                                   domain="[('job_id', '=', job_id)]")
    
    date_activity = fields.Datetime('Waktu', default=fields.Datetime.now, required=True)
    notes = fields.Text('Catatan Gudang')
    
    state = fields.Selection([
        ('draft', 'Draft'), 
        ('done', 'Selesai')
    ], default='draft', string='Status')

    def action_confirm(self):
        for rec in self:
            # 1. Validasi Keamanan (Gate Out)
            if rec.activity_type == 'out':
                # Cek apakah Job sudah SPPB (Lunas Pajak & Izin Keluar)
                # Kita izinkan status 'sppb' ATAU 'paid' (jika alurnya skip sppb)
                if rec.job_id.state not in ['sppb', 'paid']:
                    raise ValidationError(
                        f"DILARANG KELUAR! Job {rec.job_id.name} statusnya masih '{rec.job_id.state}'.\n"
                        "Pastikan Pajak Lunas dan SPPB terbit sebelum konfirmasi Gate Out."
                    )
            
            # 2. Update Status Logistik Sendiri
            rec.write({'state': 'done'})
            
            # 3. Otomatis Close Job (Jika ini Gate Out)
            if rec.activity_type == 'out':
                rec.job_id.write({'state': 'done'})
                rec.job_id.message_post(body=f"Gate Out Selesai. Truk {rec.vehicle_no} membawa kontainer keluar. Job Closed.")