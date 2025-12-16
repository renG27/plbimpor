from odoo import models, fields, api, _
from odoo.exceptions import ValidationError, UserError
import requests
from bs4 import BeautifulSoup
import re
from datetime import datetime, timedelta
import logging # Tambahkan ini di paling atas
_logger = logging.getLogger(__name__)

class ImportKursKemenkeu(models.Model):
    _name = 'import.kurs.kemenkeu'
    _description = 'Master Kurs Pajak (Kemenkeu)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start_date desc, id desc'

    name = fields.Char('Nomor SK / Referensi', required=True, default='Draft', tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed (Locked)')
    ], string='Status', default='draft', tracking=True)

    # --- PERIODE BERLAKU ---
    start_date = fields.Date('Tanggal Mulai (Rabu)', required=True, tracking=True)
    end_date = fields.Date('Tanggal Selesai (Selasa)', required=True, tracking=True)

    # --- BUKTI OTENTIK (AUDIT TRAIL) ---
    evidence_file = fields.Binary('File Bukti (PDF/Img)', attachment=True, help="Upload Screenshot Web Kemenkeu atau PDF KMK")
    evidence_name = fields.Char('Nama File')
    
    is_verified = fields.Boolean('Saya menyatakan data sudah diverifikasi sesuai web resmi Kemenkeu', default=False, tracking=True)
    
    source_url = fields.Char('URL Sumber', default='https://fiskal.kemenkeu.go.id/informasi-publik/kurs-pajak')
    confirmed_uid = fields.Many2one('res.users', 'Dikonfirmasi Oleh', readonly=True)
    confirmed_date = fields.Datetime('Waktu Konfirmasi', readonly=True)

    scrape_index_code = fields.Integer('Posisi Kolom Kode', default=1, 
                                       help="Urutan kolom Kode Mata Uang di website (Dimulai dari 0)")
    scrape_index_rate = fields.Integer('Posisi Kolom Nilai', default=2, 
                                       help="Urutan kolom Nilai Rupiah di website")
    
    # --- DETAIL KURS ---
    line_ids = fields.One2many('import.kurs.kemenkeu.line', 'header_id', string='Detail Kurs')

    # =========================================================
    # ACTION: SCRAPING / FETCH DATA
    # =========================================================
    def action_fetch_kemenkeu(self):
        self.ensure_one()
        try:
            # 1. KONEKSI
            url = self.source_url
            headers = {'User-Agent': 'Mozilla/5.0'}
            response = requests.get(url, headers=headers, timeout=10)
            
            if response.status_code != 200:
                raise UserError("Gagal terhubung ke website Kemenkeu.")

            soup = BeautifulSoup(response.content, 'html.parser')
            self.line_ids.unlink()

            # 2. CARI TABEL
            tables = soup.find_all('table')
            if not tables:
                raise UserError("Tabel tidak ditemukan di HTML.")
            
            target_table = tables[0]
            lines_to_create = []
            rows = target_table.find_all('tr')
            
            # Ambil Settingan User
            idx_code = self.scrape_index_code # Default: 1
            idx_rate = self.scrape_index_rate # Default: 2
            
            _logger.info(f"DEBUG SCRAPER - Mulai Loop {len(rows)} baris. Index: {idx_code} & {idx_rate}")

            # 3. LOOPING BARIS
            for i, row in enumerate(rows):
                cols = row.find_all('td')
                max_needed = max(idx_code, idx_rate)
                
                if len(cols) > max_needed:
                    # Ambil Text Mentah
                    raw_text_full = cols[idx_code].text.strip() # Cth: "Dolar Amerika Serikat (USD)"
                    rate_text = cols[idx_rate].text.strip()     # Cth: "16.647,00"
                    
                    # Validasi Header (Skip jika text 'Mata Uang')
                    if "Mata Uang" in raw_text_full:
                        continue

                    # --- LOGIKA PENCARIAN BERTINGKAT ---
                    valuta = False
                    
                    # A. PRIORITAS 1: Cari berdasarkan ALIAS (Hafalan)
                    # Sistem cek apakah kalimat panjang ini sudah dikenal sebelumnya?
                    valuta = self.env['import.reference'].search([
                        ('category', '=', 'valuta'),
                        ('kemenkeu_alias', '=', raw_text_full)
                    ], limit=1)
                    
                    # B. PRIORITAS 2: Bedah Kurung (Analisa Cerdas)
                    # Jika Alias tidak ketemu, cari teks di dalam tanda kurung (...)
                    if not valuta:
                        # Regex: Cari apapun di dalam kurung ()
                        match = re.search(r'\((.*?)\)', raw_text_full)
                        if match:
                            extracted_code = match.group(1).strip().upper() # Hasil: "USD"
                            
                            # Cek apakah kode hasil bedah ada di Master?
                            if len(extracted_code) == 3:
                                valuta = self.env['import.reference'].search([
                                    ('category', '=', 'valuta'),
                                    ('code', '=', extracted_code)
                                ], limit=1)
                                
                                # === [AUTO LEARNING] ===
                                # Jika ketemu via bedah kurung, SIMPAN kalimat aslinya ke Alias
                                # Supaya minggu depan langsung ketemu di Prioritas 1
                                if valuta:
                                    _logger.info(f"DEBUG LEARNING: Menyimpan Alias '{raw_text_full}' untuk {valuta.code}")
                                    valuta.sudo().write({'kemenkeu_alias': raw_text_full})

                    # C. Parsing Angka
                    try:
                        rate_clean = rate_text.replace('.', '').replace(',', '.')
                        rate_float = float(rate_clean)
                    except:
                        _logger.info(f"DEBUG ROW {i}: Gagal convert angka '{rate_text}'")
                        continue 

                    # D. Simpan Hasil
                    if valuta:
                        lines_to_create.append({
                            'header_id': self.id,
                            'valuta_id': valuta.id,
                            'rate': rate_float,
                            'kemenkeu_alias': raw_text_full # Tampilkan nama aslinya di tabel transaksi
                        })
                    else:
                        _logger.info(f"DEBUG SKIP: Tidak mengenali mata uang '{raw_text_full}'.")

            # 4. FINALISASI
            if lines_to_create:
                self.env['import.kurs.kemenkeu.line'].create(lines_to_create)
                self.message_post(body=f"Berhasil menarik {len(lines_to_create)} data kurs.")
            else:
                raise UserError("Data terbaca tapi tidak ada Mata Uang yang cocok.\n"
                                "Cek Log Docker. Pastikan Master Reference (USD, AUD, dll) sudah dibuat.")

        except Exception as e:
            _logger.error(f"DEBUG ERROR: {str(e)}")
            raise UserError(f"Error: {str(e)}")
    # =========================================================
    # ACTION: LOCK & CONFIRM
    # =========================================================
    def action_confirm(self):
        self.ensure_one()
        errors = []
        
        # 1. Cek Checklist Pernyataan
        if not self.is_verified:
            errors.append("- Anda BELUM mencentang pernyataan verifikasi.")
            
        # 2. Cek File Bukti (PDF/Image)
        if not self.evidence_file:
            errors.append("- Bukti Fisik (Screenshot/PDF) BELUM diupload.")
            
        # 3. Cek Kelengkapan Data
        if not self.line_ids:
            errors.append("- Tabel Kurs masih kosong.")
            
        if errors:
            raise ValidationError("GAGAL KONFIRMASI!\n" + "\n".join(errors))
            
        # Jika Lolos -> Kunci Data
        self.write({
            'state': 'confirmed',
            'confirmed_uid': self.env.user.id,
            'confirmed_date': fields.Datetime.now()
        })


class ImportKursKemenkeuLine(models.Model):
    _name = 'import.kurs.kemenkeu.line'
    _description = 'Detail Nilai Kurs'

    header_id = fields.Many2one('import.kurs.kemenkeu', string='Header', ondelete='cascade')
    
    valuta_id = fields.Many2one('import.reference', string='Mata Uang', 
                                domain=[('category', '=', 'valuta')], required=True)
    
    kemenkeu_alias = fields.Char(related='valuta_id.kemenkeu_alias', readonly=False, 
                                 string='Alias Web (Training)',
                                 help="Edit disini jika nama di website Kemenkeu beda/berubah.")

    rate = fields.Float('Nilai Kurs (IDR)', required=True, digits=(12, 2))

    state = fields.Selection(related='header_id.state', store=True, string='Status Header')
    
    sk_number = fields.Char(related='header_id.name', string='Nomor SK', store=True)
    start_date = fields.Date(related='header_id.start_date', string='Tgl Mulai', store=True)
    end_date = fields.Date(related='header_id.end_date', string='Tgl Selesai', store=True)