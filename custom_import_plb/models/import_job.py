from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
from datetime import datetime
import random
from odoo.exceptions import UserError

class ImportJob(models.Model):
    _name = 'import.job'
    _description = 'Job Transaksi Import & PLB'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    # --- IDENTITAS JOB ---
    name = fields.Char('No Job', required=True, copy=False, readonly=True, default='New', tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('ready', 'Ready to Send'),
        ('sent', 'Sent to Ceisa'),
        ('billing', 'Billing Issued'),
        ('paid', 'Tax Paid'),
        ('sppb', 'SPPB (Siap Keluar)'),
        ('done', 'Done (Barang Keluar)'),
        ('cancel', 'Cancelled')
    ], default='draft', string='Status', tracking=True, index=True)

    # --- CONFIGURASI DOKUMEN ---
    doc_type = fields.Selection([
        ('20', 'BC 2.0 - Impor Umum'),
        ('16', 'BC 1.6 - Masuk PLB'),
        ('28', 'BC 2.8 - Keluar PLB Lokal'),
        ('33', 'BC 3.3 - Keluar PLB Ekspor'),
        ('331', 'P3BET - Konsolidasi')
    ], string='Tipe Dokumen', required=True, tracking=True)
    
    is_intangible = fields.Boolean('Barang Tidak Berwujud', default=False)
    is_demo_mode = fields.Boolean(compute='_compute_demo')

    # --- ENTITAS (PIHAK TERKAIT) ---
    importir_id = fields.Many2one('import.partner', string='Importir (Kode 1)', domain=[('type','=','importir')])
    plb_owner_id = fields.Many2one('import.partner', string='Pengusaha PLB (Kode 3)', domain=[('type','=','plb')])
    supplier_id = fields.Many2one('import.partner', string='Supplier/Pengirim', domain=[('type','=','supplier')])
    ppjk_id = fields.Many2one('import.partner', string='PPJK (Kode 4)', domain=[('type','=','ppjk')])
    owner_id = fields.Many2one('import.partner', string='Pemilik Barang', domain=[('type','=','importir')])

    # --- LOKASI & PENGANGKUTAN ---
    office_id = fields.Many2one('import.office', string='KPPBC Pengawas')
    loading_port_id = fields.Many2one('import.port', string='Pelabuhan Muat')
    discharge_port_id = fields.Many2one('import.port', string='Pelabuhan Bongkar')
    transport_mode_id = fields.Many2one('import.reference', string='Cara Angkut', domain=[('category','=','transport')])
    vessel_name = fields.Char('Nama Sarana Pengangkut (Kapal/Pesawat)')
    voyage_no = fields.Char('No. Voyage / Flight')
    arrival_date_eta = fields.Date('Perkiraan Tiba (ETA)')

    # --- NILAI & VALUTA ---
    valuta_id = fields.Many2one('import.reference', string='Mata Uang', domain=[('category','=','valuta')])
    ndpbm = fields.Float('NDPBM (Kurs Pajak)', default=1.0)
    
    cif = fields.Float('Nilai CIF (Asing)', required=True, default=0.0, help="Nilai sesuai Invoice/BL Header")
    freight = fields.Float('Freight', default=0.0)
    insurance = fields.Float('Asuransi', default=0.0)
    
    # --- AUTO COMPUTE TOTAL ---
    cif_total = fields.Float('Total CIF (Hitung)', compute='_compute_totals', store=True, help="Penjumlahan otomatis dari detail barang")
    bruto_total = fields.Float('Total Bruto (Kg)', required=True, default=0.0, help="Isi manual sesuai B/L")
    netto_total = fields.Float('Total Netto (Kg)', compute='_compute_totals', store=True)

    # --- DATA RESPON CEISA (Readonly) ---
    aju_number = fields.Char('Nomor Aju (26 Digit)', readonly=True, copy=False)
    nopen = fields.Char('Nomor Pendaftaran', readonly=True)
    nopen_date = fields.Date('Tanggal Nopen', readonly=True)
    sppb_no = fields.Char('Nomor SPPB', readonly=True)
    sppb_date = fields.Date('Tanggal SPPB', readonly=True)
    billing_code = fields.Char('Kode Billing', readonly=True)
    
    # --- RELATIONS (TABEL ANAK) ---
    line_ids = fields.One2many('import.job.line', 'job_id', string='Detail Barang')
    doc_ids = fields.One2many('import.job.document', 'job_id', string='Dokumen Pelengkap')
    container_ids = fields.One2many('import.job.container', 'job_id', string='Data Kontainer')
    finance_ids = fields.One2many('import.finance', 'job_id', string='Keuangan')
    logistics_ids = fields.One2many('import.logistics', 'job_id', string='Logistik')
    
    log_ids = fields.One2many('import.job.log', 'job_id', string='Log History')

    @api.onchange('importir_id')
    def _onchange_importir_id(self):
        """ 
        Saat Importir dipilih, otomatis isi Pemilik Barang dengan nama yang sama.
        Tapi user tetap bisa ganti manual setelahnya.
        """
        if self.importir_id:
            self.owner_id = self.importir_id

    # --- COMPUTED FIELDS ---
    
    def _compute_demo(self):
        mode = self.env['ir.config_parameter'].sudo().get_param('import.ceisa_mode')
        for rec in self: 
            rec.is_demo_mode = (mode == 'demo')

    @api.depends('line_ids.netto', 'line_ids.cif_amount')
    def _compute_totals(self):
        for job in self:
            job.netto_total = sum(line.netto for line in job.line_ids)
            job.cif_total = sum(line.cif_amount for line in job.line_ids)

    # --- ACTION METHODS ---
    @api.model
    def create(self, vals):
        if vals.get('name', 'New') == 'New':
            vals['name'] = self.env['ir.sequence'].next_by_code('import.job') or 'New'
        if not vals.get('aju_number'):
            vals['aju_number'] = f"040300-000000-{datetime.now().strftime('%Y%m%d')}-000001"
        return super(ImportJob, self).create(vals)

    def action_send_ceisa(self):
        # 1. THE IRON GATE (Double Check Validasi)
        self.action_confirm() 

        # 2. PROSES KIRIM KE API
        connector = self.env['ceisa.connector']
        res = connector.send_document(self)
        
        # --- [NEW] CATAT LOG HISTORY ---
        # Tentukan status log berdasarkan respon API
        status_log = 'success' if res.get('status') == 'OK' else 'failed'
        
        self.env['import.job.log'].create({
            'job_id': self.id,
            'name': 'Kirim Dokumen PIB (Ceisa)',
            'status': status_log,
            'message': res.get('message', 'No Message'),
            'raw_response': str(res) # Simpan respon mentah (JSON)
        })

        # 3. HANDLE RESPON
        if res.get('status') == 'OK':
            self.write({'state': 'sent'})
            self.message_post(body=f"Kirim Sukses! Tiket: {res.get('ticket')}")
            
            # 4. LOGIC DEMO MODE
            if self.is_demo_mode:
                import random
                nopen_dummy = f"{random.randint(100000, 999999)}"
                
                self.write({
                    'state': 'billing', 
                    'nopen': nopen_dummy,
                    'nopen_date': fields.Date.today(),
                    'billing_code': res.get('billing_simulated')
                })
                
                self.env['import.finance'].create({
                    'job_id': self.id,
                    'type': 'tax',
                    'amount': 25000000, 
                    'billing_code': res.get('billing_simulated')
                })
        else:
            # JIKA GAGAL: Jangan ganti status, beri notifikasi ke user
            self.message_post(body=f"Kirim ke Ceisa GAGAL! Cek Tab 'Log Sistem' untuk detail.\nPesan: {res.get('message')}")

    def action_confirm(self):
        """ Fungsi Validasi sebelum status berubah jadi Ready """
        errors = []

        for rec in self:
            # 1. Cek Mandatory Fields (Data Header)
            if not rec.importir_id:
                errors.append("- Data Importir wajib diisi.")
            if not rec.supplier_id:
                errors.append("- Data Supplier wajib diisi.")
            if not rec.office_id:
                errors.append("- Kantor Pabean Pengawas wajib dipilih.")
            if not rec.line_ids:
                errors.append("- Detail Barang tidak boleh kosong (Wajib isi minimal 1 barang).")

            # 2. Cek Logika Matematika (Bruto vs Netto)
            # Karena Bruto Header Manual, validasi ini sangat penting untuk mencegah reject bea cukai
            if rec.bruto_total < rec.netto_total:
                errors.append(f"- Data Aneh! Total Bruto ({rec.bruto_total} Kg) TIDAK BOLEH lebih kecil dari Netto ({rec.netto_total} Kg).")

            # 3. Cek Dokumen Wajib (Memanggil fungsi helper yang sudah dibuat)
            # Note: Jika dokumen kurang, fungsi ini akan langsung raise ValidationError sendiri
            rec._check_mandatory_documents()
            
            # 4. Cek HS Code (Harus 8 digit)
            for line in rec.line_ids:
                if not line.hs_code or len(line.hs_code) < 8:
                    errors.append(f"- Barang '{line.product_id.name}': HS Code '{line.hs_code}' tidak valid (Minimal 8 digit).")

        # Jika ada error terkumpul, tampilkan semua sekaligus
        if errors:
            raise ValidationError("Validasi Gagal! Mohon perbaiki data berikut:\n" + "\n".join(errors))
        
        # Jika lolos semua validasi -> Ganti Status
        self.write({'state': 'ready'})

    def _check_mandatory_documents(self):
        """ Helper: Cek kelengkapan dokumen wajib (Dinamis dari Master Data) """
        for rec in self:
            # 1. Cari Dokumen Wajib dari Master Reference
            # (Hanya yang dicentang 'Wajib untuk PIB')
            mandatory_types = self.env['import.reference'].search([
                ('category', '=', 'doc_type'),
                ('required_for_pib', '=', True)
            ])
            
            if not mandatory_types:
                return # Kalau tidak ada yg wajib, loloskan saja

            # 2. Cek Dokumen Uploaded
            # Kita pakai looping agar bisa sekalian cek File PDF
            missing_errors = []
            
            for doc_type in mandatory_types:
                # Cari apakah ada baris dokumen dengan tipe ini DI JOB INI
                found_doc = rec.doc_ids.filtered(lambda d: d.type_id.id == doc_type.id)
                
                if not found_doc:
                    # Kasus A: Barisnya tidak ada sama sekali
                    missing_errors.append(f"- {doc_type.name}: Belum ditambahkan.")
                else:
                    # Kasus B: Baris ada, tapi File PDF kosong
                    # (Asumsi field file di import.job.document adalah 'file_upload')
                    if not found_doc[0].file_upload:
                        missing_errors.append(f"- {doc_type.name}: Baris ada, tapi FILE PDF belum diupload.")

            # 3. Raise Error jika ada temuan
            if missing_errors:
                error_msg = "\n".join(missing_errors)
                raise ValidationError(f"GAGAL CONFIRM!\nDokumen Wajib (PIB) belum lengkap:\n{error_msg}")
    
    def action_update_kurs(self):
        self.ensure_one()
        
        # 1. Validasi
        if not self.valuta_id:
            raise UserError("Harap pilih Mata Uang terlebih dahulu.")

        # 2. Bypass IDR
        if self.valuta_id.code == 'IDR':
            self.ndpbm = 1.0
            return

        # 3. Logic Cari Kurs
        target_date = fields.Date.context_today(self)

        rate_line = self.env['import.kurs.kemenkeu.line'].search([
            ('valuta_id', '=', self.valuta_id.id),
            ('state', '=', 'confirmed'),
            ('start_date', '<=', target_date),
            ('end_date', '>=', target_date)
        ], limit=1, order='id desc')

        if rate_line:
            # Update Nilai
            self.ndpbm = rate_line.rate
            
            # === [PERBAIKAN DISINI] ===
            # Tambahkan 'next': reload agar layar berkedip dan angka baru muncul
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Sukses',
                    'message': f"Kurs Realisasi updated: {rate_line.sk_number}",
                    'type': 'success',
                    'sticky': False,
                    'next': {'type': 'ir.actions.client', 'tag': 'reload'} # <--- INI KUNCINYA
                }
            }
        else:
            # Error Handling (Logic Anda sudah bagus)
            last_record = self.env['import.kurs.kemenkeu.line'].search([
                ('valuta_id', '=', self.valuta_id.id),
                ('state', '=', 'confirmed')
            ], limit=1, order='end_date desc')
            
            last_info = f"Data terakhir: s/d {last_record.end_date}" if last_record else "History kosong."

            raise UserError(
                f"⛔ GAGAL UPDATE KURS!\n\n"
                f"Sistem tidak menemukan Kurs Pajak untuk tanggal hari ini ({target_date}).\n"
                f"Info: {last_info}\n\n"
                f"Segera minta Finance update Master Kurs Kemenkeu sebelum submit PIB!"
            )