from odoo import models, fields, api

class ImportFinance(models.Model):
    _name = 'import.finance'
    _description = 'Finance, Billing & Cost'
    _rec_name = 'billing_code'

    job_id = fields.Many2one('import.job', string='Job Referensi', required=True, ondelete='cascade')
    
    type = fields.Selection([
        ('tax', 'Pajak Impor (Billing)'),
        ('ops', 'Biaya Operasional'),
        ('inv', 'Invoice Customer')
    ], string="Tipe Transaksi", required=True)
    
    billing_code = fields.Char('Kode Billing / Ref')
    amount = fields.Float('Nominal (IDR)', required=True)
    due_date = fields.Date('Jatuh Tempo')
    
    # --- FIELD TAMBAHAN (SUPAYA LEBIH REAL) ---
    payment_date = fields.Date('Tanggal Bayar')
    notes = fields.Text('Catatan / Keterangan')
    
    # Field Upload Bukti Bayar (Struk Bank/BPN)
    payment_proof = fields.Binary('Bukti Bayar')
    payment_filename = fields.Char('Nama File Bukti')

    state = fields.Selection([
        ('unpaid', 'Belum Bayar'),
        ('paid', 'Lunas')
    ], default='unpaid', string="Status Bayar")

    def action_mark_paid(self):
        # 1. Set Tanggal Bayar otomatis ke HARI INI jika user tidak isi manual
        if not self.payment_date:
            self.payment_date = fields.Date.today()

        # 2. Update Status Finance jadi Paid
        self.write({'state': 'paid'})
        
        # 3. Update Status Job Utama (Logic Trigger)
        if self.type == 'tax':
            # Jika Demo Mode, Anggap SPPB langsung terbit detik ini juga
            if self.job_id.is_demo_mode:
                # Generate nomor SPPB dummy dari billing code
                safe_bill = self.billing_code if self.billing_code else '000000'
                
                self.job_id.write({
                    'state': 'sppb',  # UBAH STATUS JOB JADI SPPB (HIJAU)
                    'sppb_no': f"SPPB-040300-{safe_bill[:6]}",
                    'sppb_date': fields.Date.today()
                })
                self.job_id.message_post(body=f"[DEMO] Pembayaran Billing {self.billing_code} Diterima. SPPB Terbit Otomatis.")
            else:
                # Normal Mode: Status Job jadi 'Paid' (Menunggu SPPB asli dari Ceisa)
                self.job_id.write({'state': 'paid'})
                self.job_id.message_post(body=f"Pembayaran Billing {self.billing_code} Diterima. Menunggu SPPB.")