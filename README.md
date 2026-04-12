# EcoSweep - Smart Waste Management Platform

## Ringkasan Ide
EcoSweep adalah aplikasi web manajemen persampahan untuk kolaborasi antara warga dan pemerintah daerah.

- Nama aplikasi: EcoSweep
- Domain: Sistem Manajemen Persampahan
- Target pengguna: masyarakat, dinas kebersihan, admin pemerintah

Fokus utama aplikasi bukan hanya pelaporan, tetapi juga visibilitas operasional lapangan lewat dashboard analitik, jadwal publik, dan monitoring tim kebersihan.

## Fitur Unggulan
1. Pelaporan sampah liar oleh warga dengan upload foto ke AWS S3.
2. Dashboard publik berisi statistik, grafik tren laporan, jadwal pengangkutan, dan progres tim kebersihan.
3. Dashboard admin untuk update status laporan, menambah jadwal angkut, serta memonitor progres tim dalam bentuk tabel dan visual progress.

## Arsitektur Cloud (Sesuai Ketentuan)
- EC2: host aplikasi Flask + Gunicorn dalam container Docker.
- RDS: penyimpanan data aplikasi (MySQL/PostgreSQL).
- S3: penyimpanan file foto laporan.
- GitHub Actions: pipeline CI/CD build dan deploy ke EC2.

## Menjalankan Lokal
1. Isi file `.env`.
2. Install dependency:
   ```bash
   pip install -r requirements.txt
   ```
3. Jalankan aplikasi:
   ```bash
   python app.py
   ```
4. Akses:
   - http://127.0.0.1:5000
   - http://127.0.0.1:5000/admin

## Menjalankan Dengan Docker
```bash
docker build -t ecosweep .
docker run -d --name ecosweep -p 5000:5000 --env-file .env ecosweep
```

### Catatan penting Docker + MySQL lokal
Jika MySQL berjalan di host Windows dan aplikasi berjalan di container Docker, jangan gunakan `localhost` pada `DATABASE_URL` di env Docker. Gunakan host berikut:

```env
DATABASE_URL=mysql+pymysql://root:@host.docker.internal:3306/ecosweep_db
```

Praktik yang disarankan:
1. Simpan env khusus Docker di file terpisah (contoh: `.env.docker`).
2. Jalankan container dengan env file tersebut:

```bash
docker run -d --name ecosweep -p 5000:5000 --env-file .env.docker ecosweep
```

File `.env` tidak ikut dimasukkan ke image karena dikecualikan oleh `.dockerignore`.

## Kebutuhan Secrets GitHub Actions
- `EC2_HOST`
- `EC2_USER`
- `EC2_SSH_KEY`

Tambahkan juga `.env` pada server EC2 agar konfigurasi AWS RDS/S3 terbaca saat container dijalankan.
