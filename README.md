# SehatLink - Sistem Booking Layanan Puskesmas

## Ringkasan Ide
SehatLink adalah aplikasi web kesehatan masyarakat untuk layanan booking puskesmas dan monitoring kesehatan lingkungan berbasis cloud.

- Nama aplikasi: SehatLink
- Domain: Sistem Kesehatan Masyarakat
- Target pengguna: masyarakat, tenaga puskesmas, admin pemerintah

## Fitur Utama
1. Booking layanan puskesmas oleh warga dengan upload berkas rujukan ke AWS S3.
2. Dashboard publik berisi status booking, jadwal dokter/poli, serta ringkasan indikator kesehatan masyarakat.
3. Dashboard admin untuk validasi status booking, kelola jadwal layanan, dan input monitoring penyakit/indikator kesehatan.

## Halaman Aplikasi
1. Halaman portal masyarakat: `/`
2. Halaman detail booking: `/booking/<booking_id>`
3. Halaman dashboard admin: `/admin`

## Arsitektur Cloud (Sesuai Ketentuan UTS)
- EC2: host aplikasi Flask + Gunicorn dalam container Docker.
- RDS: penyimpanan data aplikasi (MySQL/PostgreSQL).
- S3: penyimpanan file berkas booking/rujukan.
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
docker build -t sehatlink .
docker run -d --name sehatlink -p 5000:5000 --env-file .env sehatlink
```

### Catatan penting Docker + MySQL lokal
Jika MySQL berjalan di host Windows dan aplikasi berjalan di container Docker, jangan gunakan `localhost` pada `DATABASE_URL` di env Docker. Gunakan host berikut:

```env
DATABASE_URL=mysql+pymysql://root:@host.docker.internal:3306/sehatlink_db
```

Praktik yang disarankan:
1. Simpan env khusus Docker di file terpisah (contoh: `.env.docker`).
2. Jalankan container dengan env file tersebut:

```bash
docker run -d --name sehatlink -p 5000:5000 --env-file .env.docker sehatlink
```

File `.env` tidak ikut dimasukkan ke image karena dikecualikan oleh `.dockerignore`.

## Kebutuhan Secrets GitHub Actions
- `EC2_HOST`
- `EC2_USER`
- `EC2_SSH_KEY`
- `DATABASE_URL`
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`
- `AWS_REGION`
- `S3_BUCKET_NAME`
- `SECRET_KEY`

Tambahkan juga `.env` pada server EC2 agar konfigurasi AWS RDS/S3 terbaca saat container dijalankan.
