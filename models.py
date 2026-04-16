from datetime import datetime

from flask_sqlalchemy import SQLAlchemy


db = SQLAlchemy()


class PatientBooking(db.Model):
    __tablename__ = "patient_bookings"

    id = db.Column(db.Integer, primary_key=True)
    patient_name = db.Column(db.String(120), nullable=False)
    national_id = db.Column(db.String(30), nullable=False)
    service_unit = db.Column(db.String(120), nullable=False)
    booking_date = db.Column(db.Date, nullable=False)
    complaint = db.Column(db.Text, nullable=True)
    referral_url = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(50), nullable=False, default="Diajukan")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class ClinicSchedule(db.Model):
    __tablename__ = "clinic_schedules"

    id = db.Column(db.Integer, primary_key=True)
    poli_name = db.Column(db.String(120), nullable=False)
    doctor_name = db.Column(db.String(120), nullable=False)
    day_name = db.Column(db.String(20), nullable=False)
    start_time = db.Column(db.String(10), nullable=False)
    end_time = db.Column(db.String(10), nullable=False)
    daily_quota = db.Column(db.Integer, nullable=False, default=20)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class CommunityHealthRecord(db.Model):
    __tablename__ = "community_health_records"

    id = db.Column(db.Integer, primary_key=True)
    area_name = db.Column(db.String(120), nullable=False)
    indicator_name = db.Column(db.String(120), nullable=False)
    case_count = db.Column(db.Integer, nullable=False, default=0)
    alert_level = db.Column(db.String(20), nullable=False, default="Normal")
    report_date = db.Column(db.Date, nullable=False)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
