from odoo import models, fields, api
from odoo.exceptions import ValidationError

# --- PARTNER CUSTOM (Importir/Supplier/PLB) ---
class ImportPartner(models.Model):
    _name = 'import.partner'
    _description = 'Data Partner Ekspor Impor'
    _inherit = ['mail.thread']
    _rec_name = 'name'

    name = fields.Char('Nama Perusahaan', required=True, tracking=True)
    address = fields.Text('Alamat Lengkap')
    country_code = fields.Char('Kode Negara (2 Digit)', size=2, help="Misal: ID, SG, CN")
    
    # NPWP tidak required di level database, tapi divalidasi via python constrains
    npwp = fields.Char('NPWP (15/16 Digit)') 
    
    nib = fields.Char('NIB')
    identitas_type = fields.Selection([
        ('0', 'NPWP 12 Digit'),
        ('1', 'NPWP 10 Digit'),
        ('5', 'NPWP 15 Digit')
    ], string='Jenis Identitas Ceisa', default='5')

    # Peran
    type = fields.Selection([
        ('importir', 'Importir (Wajib NPWP)'),
        ('supplier', 'Supplier Luar Negeri'),
        ('ppjk', 'PPJK (Wajib NPWP)'),
        ('plb', 'Pengusaha PLB (Wajib NPWP)'),
        ('buyer', 'Pembeli')
    ], string='Tipe Partner', required=True, default='importir')

    # Validasi Bersyarat
    @api.constrains('type', 'npwp')
    def _check_npwp_requirement(self):
        for rec in self:
            # Jika tipe Importir, PPJK, atau PLB -> WAJIB NPWP
            if rec.type in ['importir', 'ppjk', 'plb']:
                if not rec.npwp:
                    raise ValidationError(f"NPWP Wajib diisi untuk partner tipe {dict(rec._fields['type'].selection).get(rec.type)}!")

# --- PRODUK CUSTOM ---
class ImportProduct(models.Model):
    _name = 'import.product'
    _description = 'Master Barang & HS Code'
    _inherit = ['mail.thread']
    
    code = fields.Char('Kode Barang Internal', required=True, index=True)
    name = fields.Char('Uraian Barang (Indonesia)', required=True)
    hs_code = fields.Char('HS Code (8-10 Digit)', required=True)
    
    # Relasi ke referensi satuan
    uom_id = fields.Many2one('import.reference', string='Satuan Default', domain=[('category', '=', 'uom')])
    
    price_estim = fields.Float('Harga Estimasi (Satuan)')

    # >>> NEW: Field tambahan agar sesuai dengan Form View XML
    brand = fields.Char('Merk/Brand')
    lartas = fields.Boolean('Lartas?', default=False, help="Centang jika barang ini terkena aturan Lartas")
    description = fields.Text('Spesifikasi Teknis', help="Deskripsi detail barang untuk keperluan Bea Cukai")

# --- KANTOR PABEAN ---
class ImportOffice(models.Model):
    _name = 'import.office'
    _description = 'Kantor Pabean'
    _rec_name = 'display_name'
    
    code = fields.Char('Kode Kantor', required=True)
    name = fields.Char('Nama Kantor')
    display_name = fields.Char(compute='_compute_name', store=True)

    # >>> NEW: Field tambahan
    address = fields.Text('Alamat Kantor')
    phone = fields.Char('No. Telepon')
    
    @api.depends('code', 'name')
    def _compute_name(self):
        for rec in self: rec.display_name = f"[{rec.code}] {rec.name}"

# --- PELABUHAN ---
class ImportPort(models.Model):
    _name = 'import.port'
    _description = 'Pelabuhan Dunia'
    _rec_name = 'display_name'
    
    code = fields.Char('Kode Pelabuhan', required=True)
    name = fields.Char('Nama Pelabuhan')
    
    # >>> UPDATE: Menggunakan Many2one ke res.country lebih standar daripada Char manual
    country_id = fields.Many2one('res.country', string='Negara')
    
    # Opsi: Jika mau tetap simpan kode negara string manual (legacy), biarkan ini. 
    # Tapi di XML saya pakai country_id. 
    # country_code = fields.Char('Kode Negara') 

    display_name = fields.Char(compute='_compute_name', store=True)

    # >>> NEW: Field flag lokal/internasional (opsional, ada di XML form)
    is_local = fields.Boolean('Pelabuhan Lokal', default=False)

    @api.depends('code', 'name')
    def _compute_name(self):
        for rec in self: rec.display_name = f"[{rec.code}] {rec.name}"

# --- REFERENSI GENERIK ---
class ImportReference(models.Model):
    _name = 'import.reference'
    _description = 'Referensi Umum Ceisa'
    _rec_name = 'name'
    
    category = fields.Selection([
        ('uom', 'Satuan Barang'),
        ('packaging', 'Jenis Kemasan'),
        ('doc_type', 'Jenis Dokumen Pelengkap'),
        ('transport', 'Cara Angkut'),
        ('container', 'Ukuran Kontainer'),
        ('valuta', 'Mata Uang')
    ], string="Kategori", required=True, index=True)
    
    code = fields.Char('Kode Ceisa', required=True)
    name = fields.Char('Uraian', required=True)
    
    # >>> NEW: Field tambahan standar Odoo
    description = fields.Text('Keterangan')
    active = fields.Boolean('Active', default=True) # Agar bisa di-archive kalau sudah tidak dipakai

    required_for_pib = fields.Boolean('Wajib untuk PIB?', default=False, 
                                help="Jika dicentang, Job Order TIDAK BISA CONFIRM sebelum dokumen ini diupload.")
    kemenkeu_alias = fields.Char('Kode/Nama di Web Kemenkeu')
    
    kurs_history_ids = fields.One2many(
        'import.kurs.kemenkeu.line', 
        'valuta_id', 
        string='Riwayat Kurs Pajak',
        domain=[('state', '=', 'confirmed')]
    )
    
    def name_get(self):
        return [(rec.id, f"[{rec.code}] {rec.name}") for rec in self]