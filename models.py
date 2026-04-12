from datetime import datetime

from flask_sqlalchemy import SQLAlchemy


db = SQLAlchemy()


class Report(db.Model):
    __tablename__ = "reports"

    id = db.Column(db.Integer, primary_key=True)
    reporter_name = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    photo_url = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(50), nullable=False, default="Belum Ditangani")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class CollectionSchedule(db.Model):
    __tablename__ = "collection_schedules"

    id = db.Column(db.Integer, primary_key=True)
    area_name = db.Column(db.String(120), nullable=False)
    pickup_day = db.Column(db.String(20), nullable=False)
    pickup_time = db.Column(db.String(20), nullable=False)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class CrewActivity(db.Model):
    __tablename__ = "crew_activities"

    id = db.Column(db.Integer, primary_key=True)
    crew_name = db.Column(db.String(120), nullable=False)
    area_name = db.Column(db.String(120), nullable=False)
    progress_percent = db.Column(db.Integer, nullable=False, default=0)
    activity_status = db.Column(db.String(50), nullable=False, default="Siaga")
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
