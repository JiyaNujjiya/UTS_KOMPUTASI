import os
import uuid
from datetime import datetime, timedelta

import pymysql
from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, url_for
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.utils import secure_filename

from models import ClinicSchedule, CommunityHealthRecord, PatientBooking, db
from s3_utils import upload_to_s3

load_dotenv()

app = Flask(__name__)

app.config["SECRET_KEY"] = (os.getenv("SECRET_KEY") or "dev-secret-key").strip() or "dev-secret-key"
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///sehatlink.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

db.init_app(app)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "pdf"}
BOOKING_STATUSES = ["Diajukan", "Terverifikasi", "Selesai Dilayani", "Dibatalkan"]
HEALTH_LEVELS = ["Normal", "Waspada", "Darurat"]

DAY_ORDER = {
    "Senin": 1,
    "Selasa": 2,
    "Rabu": 3,
    "Kamis": 4,
    "Jumat": 5,
    "Sabtu": 6,
    "Minggu": 7,
}

APP_NAME = "SehatLink"
TARGET_USERS = "Masyarakat, Tenaga Puskesmas, dan Admin Pemerintah"


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def get_booking_status_counts(bookings):
    counts = {status: 0 for status in BOOKING_STATUSES}
    for booking in bookings:
        if booking.status in counts:
            counts[booking.status] += 1
    return counts


def get_weekly_booking_counts(bookings):
    today = datetime.utcnow().date()
    labels = []
    values = []
    for offset in range(6, -1, -1):
        current_day = today - timedelta(days=offset)
        labels.append(current_day.strftime("%d %b"))
        values.append(sum(1 for booking in bookings if booking.created_at.date() == current_day))
    return labels, values


def ensure_mysql_database_exists(database_uri: str):
    if not database_uri.startswith("mysql+"):
        return

    url = make_url(database_uri)
    database_name = url.database
    if not database_name:
        return

    connection = pymysql.connect(
        host=url.host or "localhost",
        user=url.username or "root",
        password=url.password or "",
        port=url.port or 3306,
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{database_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
    finally:
        connection.close()


def initialize_database(database_uri: str):
    if not database_uri.startswith("mysql+"):
        db.create_all()
        return

    url = make_url(database_uri)
    database_name = url.database or "sehatlink_db"
    lock_name = f"{database_name}_init_lock"

    connection = pymysql.connect(
        host=url.host or "localhost",
        user=url.username or "root",
        password=url.password or "",
        port=url.port or 3306,
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT GET_LOCK(%s, 30)", (lock_name,))
            lock_result = cursor.fetchone()
            if not lock_result or lock_result[0] != 1:
                raise RuntimeError("Gagal mendapatkan lock inisialisasi database.")

        db.create_all()
    finally:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT RELEASE_LOCK(%s)", (lock_name,))
        finally:
            connection.close()


@app.route("/", methods=["GET"])
def index():
    bookings = PatientBooking.query.order_by(PatientBooking.created_at.desc()).all()
    latest_bookings = bookings[:8]
    schedules = ClinicSchedule.query.order_by(ClinicSchedule.day_name.asc()).all()
    schedules = sorted(schedules, key=lambda item: DAY_ORDER.get(item.day_name, 99))
    health_records = CommunityHealthRecord.query.order_by(CommunityHealthRecord.report_date.desc()).limit(6).all()

    status_counts = get_booking_status_counts(bookings)
    weekly_labels, weekly_values = get_weekly_booking_counts(bookings)

    return render_template(
        "index.html",
        app_name=APP_NAME,
        target_users=TARGET_USERS,
        latest_bookings=latest_bookings,
        schedules=schedules,
        health_records=health_records,
        total_bookings=len(bookings),
        status_counts=status_counts,
        weekly_labels=weekly_labels,
        weekly_values=weekly_values,
    )


@app.route("/booking/<int:booking_id>", methods=["GET"])
def booking_detail(booking_id: int):
    booking = PatientBooking.query.get_or_404(booking_id)
    schedules = ClinicSchedule.query.order_by(ClinicSchedule.day_name.asc()).all()
    schedules = sorted(schedules, key=lambda item: DAY_ORDER.get(item.day_name, 99))

    return render_template(
        "booking_detail.html",
        app_name=APP_NAME,
        booking=booking,
        schedules=schedules,
    )


@app.route("/booking/submit", methods=["POST"])
def submit_booking():
    patient_name = request.form.get("patient_name", "").strip()
    national_id = request.form.get("national_id", "").strip()
    service_unit = request.form.get("service_unit", "").strip()
    booking_date_text = request.form.get("booking_date", "").strip()
    complaint = request.form.get("complaint", "").strip()
    referral_file = request.files.get("referral_file")

    if not patient_name or not national_id or not service_unit or not booking_date_text:
        flash("Nama pasien, NIK, poli layanan, dan tanggal booking wajib diisi.", "danger")
        return redirect(url_for("index"))

    if len(national_id) < 8:
        flash("NIK tidak valid.", "danger")
        return redirect(url_for("index"))

    try:
        booking_date = datetime.strptime(booking_date_text, "%Y-%m-%d").date()
    except ValueError:
        flash("Format tanggal booking tidak valid.", "danger")
        return redirect(url_for("index"))

    if booking_date < datetime.utcnow().date():
        flash("Tanggal booking tidak boleh di masa lalu.", "danger")
        return redirect(url_for("index"))

    if referral_file is None or referral_file.filename == "":
        flash("Berkas rujukan wajib diunggah (gambar/PDF).", "danger")
        return redirect(url_for("index"))

    if not allowed_file(referral_file.filename):
        flash("Format berkas tidak didukung. Gunakan PNG, JPG, JPEG, WEBP, atau PDF.", "danger")
        return redirect(url_for("index"))

    sanitized_name = secure_filename(referral_file.filename)
    extension_source = sanitized_name if "." in sanitized_name else referral_file.filename
    if "." not in extension_source:
        flash("Nama berkas tidak valid.", "danger")
        return redirect(url_for("index"))

    extension = extension_source.rsplit(".", 1)[1].lower()
    unique_filename = f"bookings/{uuid.uuid4().hex}.{extension}"

    try:
        referral_url = upload_to_s3(referral_file, unique_filename)

        booking = PatientBooking(
            patient_name=patient_name,
            national_id=national_id,
            service_unit=service_unit,
            booking_date=booking_date,
            complaint=complaint or None,
            referral_url=referral_url,
        )
        db.session.add(booking)
        db.session.commit()
        flash("Booking layanan puskesmas berhasil diajukan.", "success")
    except (RuntimeError, ValueError) as exc:
        db.session.rollback()
        flash(f"Terjadi kesalahan saat upload berkas: {exc}", "danger")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Terjadi kesalahan database: {exc}", "danger")
    except Exception as exc:
        db.session.rollback()
        flash(f"Terjadi kesalahan tidak terduga: {exc}", "danger")

    return redirect(url_for("index"))


@app.route("/admin", methods=["GET"])
def admin_dashboard():
    bookings = PatientBooking.query.order_by(PatientBooking.created_at.desc()).all()
    schedules = ClinicSchedule.query.order_by(ClinicSchedule.created_at.desc()).all()
    health_records = CommunityHealthRecord.query.order_by(CommunityHealthRecord.report_date.desc()).all()

    status_counts = get_booking_status_counts(bookings)
    weekly_labels, weekly_values = get_weekly_booking_counts(bookings)
    alert_count = len([record for record in health_records if record.alert_level in ["Waspada", "Darurat"]])

    return render_template(
        "admin.html",
        app_name=APP_NAME,
        bookings=bookings,
        schedules=schedules,
        health_records=health_records,
        booking_statuses=BOOKING_STATUSES,
        health_levels=HEALTH_LEVELS,
        booking_status_counts=status_counts,
        weekly_labels=weekly_labels,
        weekly_values=weekly_values,
        total_bookings=len(bookings),
        total_schedules=len(schedules),
        total_health_records=len(health_records),
        alert_count=alert_count,
    )


@app.route("/admin/booking/update/<int:booking_id>", methods=["POST"])
def update_booking_status(booking_id: int):
    new_status = request.form.get("status", "").strip()
    if new_status not in BOOKING_STATUSES:
        flash("Status booking tidak valid.", "danger")
        return redirect(url_for("admin_dashboard"))

    booking = PatientBooking.query.get_or_404(booking_id)
    try:
        booking.status = new_status
        db.session.commit()
        flash("Status booking berhasil diperbarui.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal memperbarui status booking: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/booking/delete/<int:booking_id>", methods=["POST"])
def delete_booking(booking_id: int):
    booking = PatientBooking.query.get_or_404(booking_id)
    try:
        db.session.delete(booking)
        db.session.commit()
        flash("Data booking berhasil dihapus.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menghapus data booking: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/schedule/add", methods=["POST"])
def add_schedule():
    poli_name = request.form.get("poli_name", "").strip()
    doctor_name = request.form.get("doctor_name", "").strip()
    day_name = request.form.get("day_name", "").strip()
    start_time = request.form.get("start_time", "").strip()
    end_time = request.form.get("end_time", "").strip()
    daily_quota = request.form.get("daily_quota", "0").strip()
    notes = request.form.get("notes", "").strip()

    if not poli_name or not doctor_name or not day_name or not start_time or not end_time:
        flash("Poli, dokter, hari, jam mulai, dan jam selesai wajib diisi.", "danger")
        return redirect(url_for("admin_dashboard"))

    if day_name not in DAY_ORDER:
        flash("Hari layanan tidak valid.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        quota_value = max(1, int(daily_quota))
    except ValueError:
        flash("Kuota harian harus berupa angka.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        schedule = ClinicSchedule(
            poli_name=poli_name,
            doctor_name=doctor_name,
            day_name=day_name,
            start_time=start_time,
            end_time=end_time,
            daily_quota=quota_value,
            notes=notes or None,
        )
        db.session.add(schedule)
        db.session.commit()
        flash("Jadwal layanan puskesmas berhasil ditambahkan.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menambah jadwal layanan: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/schedule/delete/<int:schedule_id>", methods=["POST"])
def delete_schedule(schedule_id: int):
    schedule = ClinicSchedule.query.get_or_404(schedule_id)
    try:
        db.session.delete(schedule)
        db.session.commit()
        flash("Jadwal layanan berhasil dihapus.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menghapus jadwal layanan: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/health/add", methods=["POST"])
def add_health_record():
    area_name = request.form.get("area_name", "").strip()
    indicator_name = request.form.get("indicator_name", "").strip()
    case_count_text = request.form.get("case_count", "0").strip()
    alert_level = request.form.get("alert_level", "").strip()
    report_date_text = request.form.get("report_date", "").strip()
    notes = request.form.get("notes", "").strip()

    if not area_name or not indicator_name or not report_date_text:
        flash("Area, indikator penyakit, dan tanggal laporan wajib diisi.", "danger")
        return redirect(url_for("admin_dashboard"))

    if alert_level not in HEALTH_LEVELS:
        flash("Level alert kesehatan tidak valid.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        case_count = max(0, int(case_count_text))
        report_date = datetime.strptime(report_date_text, "%Y-%m-%d").date()
    except ValueError:
        flash("Jumlah kasus atau tanggal laporan tidak valid.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        record = CommunityHealthRecord(
            area_name=area_name,
            indicator_name=indicator_name,
            case_count=case_count,
            alert_level=alert_level,
            report_date=report_date,
            notes=notes or None,
        )
        db.session.add(record)
        db.session.commit()
        flash("Data monitoring kesehatan berhasil ditambahkan.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menambah data monitoring kesehatan: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/health/delete/<int:record_id>", methods=["POST"])
def delete_health_record(record_id: int):
    record = CommunityHealthRecord.query.get_or_404(record_id)
    try:
        db.session.delete(record)
        db.session.commit()
        flash("Data monitoring kesehatan berhasil dihapus.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menghapus data monitoring kesehatan: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.errorhandler(413)
def file_too_large(_error):
    flash("Ukuran file terlalu besar. Maksimal 10 MB.", "danger")
    return redirect(url_for("index"))


with app.app_context():
    ensure_mysql_database_exists(app.config["SQLALCHEMY_DATABASE_URI"])
    initialize_database(app.config["SQLALCHEMY_DATABASE_URI"])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
