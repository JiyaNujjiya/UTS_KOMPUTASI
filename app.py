import os
import uuid
from datetime import datetime, timedelta

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, url_for
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.utils import secure_filename
import pymysql

from models import CollectionSchedule, CrewActivity, Report, db
from s3_utils import upload_to_s3

# Load environment variables from .env (if available).
load_dotenv()

app = Flask(__name__)

# Security key for flash messages/session.
app.config["SECRET_KEY"] = (os.getenv("SECRET_KEY") or "dev-secret-key").strip() or "dev-secret-key"

# Database URL for AWS RDS (MySQL/PostgreSQL), with SQLite fallback for local dev.
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///ecosweep.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB upload limit.

db.init_app(app)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
REPORT_STATUSES = ["Belum Ditangani", "Sedang Dibersihkan", "Selesai"]
CREW_STATUSES = ["Siaga", "Menuju Lokasi", "Sedang Bertugas", "Selesai Shift"]
DAY_ORDER = {
    "Senin": 1,
    "Selasa": 2,
    "Rabu": 3,
    "Kamis": 4,
    "Jumat": 5,
    "Sabtu": 6,
    "Minggu": 7,
}

APP_NAME = "EcoSweep"
TARGET_USERS = "Masyarakat, Dinas Kebersihan, dan Admin Pemerintah"


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def clamp_progress(value: int) -> int:
    return max(0, min(100, value))


def get_report_status_counts(reports):
    counts = {status: 0 for status in REPORT_STATUSES}
    for report in reports:
        if report.status in counts:
            counts[report.status] += 1
    return counts


def get_weekly_report_counts(reports):
    today = datetime.utcnow().date()
    labels = []
    values = []
    for offset in range(6, -1, -1):
        current_day = today - timedelta(days=offset)
        labels.append(current_day.strftime("%d %b"))
        values.append(sum(1 for report in reports if report.created_at.date() == current_day))
    return labels, values


def ensure_mysql_database_exists(database_uri: str):
    """Create MySQL database automatically if it does not exist yet."""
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
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{database_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    finally:
        connection.close()


@app.route("/", methods=["GET"])
def index():
    reports = Report.query.order_by(Report.created_at.desc()).all()
    latest_reports = reports[:6]
    schedules = CollectionSchedule.query.order_by(CollectionSchedule.area_name.asc()).all()
    schedules = sorted(schedules, key=lambda item: DAY_ORDER.get(item.pickup_day, 99))
    crews = CrewActivity.query.order_by(CrewActivity.updated_at.desc()).all()

    status_counts = get_report_status_counts(reports)
    weekly_labels, weekly_values = get_weekly_report_counts(reports)

    return render_template(
        "index.html",
        app_name=APP_NAME,
        target_users=TARGET_USERS,
        latest_reports=latest_reports,
        schedules=schedules,
        crews=crews,
        total_reports=len(reports),
        status_counts=status_counts,
        weekly_labels=weekly_labels,
        weekly_values=weekly_values,
    )


@app.route("/submit", methods=["POST"])
def submit_report():
    reporter_name = request.form.get("reporter_name", "").strip()
    location = request.form.get("location", "").strip()
    description = request.form.get("description", "").strip()
    photo = request.files.get("photo")

    if not reporter_name or not location:
        flash("Nama dan lokasi wajib diisi.", "danger")
        return redirect(url_for("index"))

    if photo is None or photo.filename == "":
        flash("File gambar wajib diunggah.", "danger")
        return redirect(url_for("index"))

    if not allowed_file(photo.filename):
        flash("Format file tidak didukung. Gunakan PNG, JPG, JPEG, GIF, atau WEBP.", "danger")
        return redirect(url_for("index"))

    if not (photo.content_type or "").startswith("image/"):
        flash("File yang diunggah harus berupa gambar.", "danger")
        return redirect(url_for("index"))

    sanitized_name = secure_filename(photo.filename)
    extension_source = sanitized_name if "." in sanitized_name else photo.filename
    if "." not in extension_source:
        flash("Nama file tidak valid. Gunakan file gambar dengan ekstensi yang benar.", "danger")
        return redirect(url_for("index"))

    extension = extension_source.rsplit(".", 1)[1].lower()
    unique_filename = f"reports/{uuid.uuid4().hex}.{extension}"

    try:
        photo_url = upload_to_s3(photo, unique_filename)

        report = Report(
            reporter_name=reporter_name,
            location=location,
            description=description if description else None,
            photo_url=photo_url,
        )
        db.session.add(report)
        db.session.commit()

        flash("Laporan berhasil dikirim!", "success")
    except (RuntimeError, ValueError) as exc:
        db.session.rollback()
        flash(f"Terjadi kesalahan saat upload gambar: {exc}", "danger")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Terjadi kesalahan database: {exc}", "danger")
    except Exception as exc:
        db.session.rollback()
        flash(f"Terjadi kesalahan tidak terduga: {exc}", "danger")

    return redirect(url_for("index"))


@app.route("/admin", methods=["GET"])
def admin_dashboard():
    reports = Report.query.order_by(Report.created_at.desc()).all()
    schedules = CollectionSchedule.query.order_by(CollectionSchedule.created_at.desc()).all()
    crews = CrewActivity.query.order_by(CrewActivity.updated_at.desc()).all()

    report_status_counts = get_report_status_counts(reports)
    weekly_labels, weekly_values = get_weekly_report_counts(reports)

    avg_progress = int(sum(crew.progress_percent for crew in crews) / len(crews)) if crews else 0

    return render_template(
        "admin.html",
        app_name=APP_NAME,
        reports=reports,
        schedules=schedules,
        crews=crews,
        report_statuses=REPORT_STATUSES,
        crew_statuses=CREW_STATUSES,
        report_status_counts=report_status_counts,
        weekly_labels=weekly_labels,
        weekly_values=weekly_values,
        total_reports=len(reports),
        total_schedules=len(schedules),
        total_crews=len(crews),
        avg_progress=avg_progress,
    )


@app.route("/admin/update_status/<int:id>", methods=["POST"])
def update_status(id: int):
    new_status = request.form.get("status", "").strip()

    if new_status not in REPORT_STATUSES:
        flash("Status tidak valid.", "danger")
        return redirect(url_for("admin_dashboard"))

    report = Report.query.get_or_404(id)

    try:
        report.status = new_status
        db.session.commit()
        flash("Status laporan berhasil diperbarui.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal memperbarui status: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/report/delete/<int:id>", methods=["POST"])
def delete_report(id: int):
    report = Report.query.get_or_404(id)
    try:
        db.session.delete(report)
        db.session.commit()
        flash("Laporan berhasil dihapus.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menghapus laporan: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/schedule/add", methods=["POST"])
def add_schedule():
    area_name = request.form.get("area_name", "").strip()
    pickup_day = request.form.get("pickup_day", "").strip()
    pickup_time = request.form.get("pickup_time", "").strip()
    notes = request.form.get("notes", "").strip()

    if not area_name or not pickup_day or not pickup_time:
        flash("Area, hari, dan jam angkut wajib diisi.", "danger")
        return redirect(url_for("admin_dashboard"))

    if pickup_day not in DAY_ORDER:
        flash("Hari pengangkutan tidak valid.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        schedule = CollectionSchedule(
            area_name=area_name,
            pickup_day=pickup_day,
            pickup_time=pickup_time,
            notes=notes or None,
        )
        db.session.add(schedule)
        db.session.commit()
        flash("Jadwal pengangkutan berhasil ditambahkan.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menambah jadwal: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/schedule/update/<int:id>", methods=["POST"])
def update_schedule(id: int):
    schedule = CollectionSchedule.query.get_or_404(id)
    area_name = request.form.get("area_name", "").strip()
    pickup_day = request.form.get("pickup_day", "").strip()
    pickup_time = request.form.get("pickup_time", "").strip()
    notes = request.form.get("notes", "").strip()

    if not area_name or not pickup_day or not pickup_time:
        flash("Area, hari, dan jam angkut wajib diisi.", "danger")
        return redirect(url_for("admin_dashboard"))

    if pickup_day not in DAY_ORDER:
        flash("Hari pengangkutan tidak valid.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        schedule.area_name = area_name
        schedule.pickup_day = pickup_day
        schedule.pickup_time = pickup_time
        schedule.notes = notes or None
        db.session.commit()
        flash("Jadwal pengangkutan berhasil diperbarui.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal memperbarui jadwal: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/schedule/delete/<int:id>", methods=["POST"])
def delete_schedule(id: int):
    schedule = CollectionSchedule.query.get_or_404(id)
    try:
        db.session.delete(schedule)
        db.session.commit()
        flash("Jadwal pengangkutan berhasil dihapus.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menghapus jadwal: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/crew/add", methods=["POST"])
def add_crew_activity():
    crew_name = request.form.get("crew_name", "").strip()
    area_name = request.form.get("area_name", "").strip()
    progress_text = request.form.get("progress_percent", "0").strip()
    activity_status = request.form.get("activity_status", "").strip()

    if not crew_name or not area_name:
        flash("Nama tim dan area kerja wajib diisi.", "danger")
        return redirect(url_for("admin_dashboard"))

    if activity_status not in CREW_STATUSES:
        flash("Status aktivitas tim tidak valid.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        progress_percent = clamp_progress(int(progress_text))
    except ValueError:
        flash("Progress harus berupa angka 0-100.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        crew_activity = CrewActivity(
            crew_name=crew_name,
            area_name=area_name,
            progress_percent=progress_percent,
            activity_status=activity_status,
        )
        db.session.add(crew_activity)
        db.session.commit()
        flash("Aktivitas tim kebersihan berhasil ditambahkan.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menambah aktivitas tim: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/crew/update/<int:id>", methods=["POST"])
def update_crew_activity(id: int):
    crew = CrewActivity.query.get_or_404(id)
    progress_text = request.form.get("progress_percent", str(crew.progress_percent)).strip()
    activity_status = request.form.get("activity_status", crew.activity_status).strip()

    if activity_status not in CREW_STATUSES:
        flash("Status aktivitas tim tidak valid.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        crew.progress_percent = clamp_progress(int(progress_text))
        crew.activity_status = activity_status
        db.session.commit()
        flash("Aktivitas tim berhasil diperbarui.", "success")
    except ValueError:
        db.session.rollback()
        flash("Progress harus berupa angka 0-100.", "danger")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal memperbarui aktivitas tim: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/crew/delete/<int:id>", methods=["POST"])
def delete_crew_activity(id: int):
    crew = CrewActivity.query.get_or_404(id)
    try:
        db.session.delete(crew)
        db.session.commit()
        flash("Aktivitas tim berhasil dihapus.", "success")
    except SQLAlchemyError as exc:
        db.session.rollback()
        flash(f"Gagal menghapus aktivitas tim: {exc}", "danger")

    return redirect(url_for("admin_dashboard"))


@app.errorhandler(413)
def file_too_large(_error):
    flash("Ukuran file terlalu besar. Maksimal 10 MB.", "danger")
    return redirect(url_for("index"))


with app.app_context():
    ensure_mysql_database_exists(app.config["SQLALCHEMY_DATABASE_URI"])
    db.create_all()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
