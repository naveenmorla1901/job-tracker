# app/db/models.py
import os
import enum
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Text, Table, UniqueConstraint, Boolean, JSON, Enum
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime, timezone

# Check if we're using SQLite (for testing)
TESTING = os.environ.get("TESTING", "False").lower() in ("true", "1", "t")

Base = declarative_base()

# User role enum
class UserRole(enum.Enum):
    REGULAR = "regular"
    PREMIUM = "premium"
    ADMIN = "admin"

# Association table for many-to-many relationship between Job and Role
job_roles = Table(
    'job_roles',
    Base.metadata,
    Column('job_id', Integer, ForeignKey('jobs.id'), primary_key=True),
    Column('role_id', Integer, ForeignKey('roles.id'), primary_key=True)
)

class Job(Base):
    """Job posting information model"""
    __tablename__ = 'jobs'
    
    id = Column(Integer, primary_key=True, index=True)
    # External job ID. Not globally unique: different companies routinely reuse
    # the same numeric requisition IDs. Uniqueness is enforced per company by
    # uix_job_company below.
    job_id = Column(String(255), index=True, nullable=False)
    job_title = Column(String(255), nullable=False)
    # TEXT: multi-site postings list every location and pass 1,600 characters
    location = Column(Text)
    job_url = Column(String(1024), nullable=False)
    company = Column(String(255), nullable=False, index=True)  # Store the company name
    date_posted = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    employment_type = Column(String(50))
    description = Column(Text)
    first_seen = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_updated = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Use standard JSON type for SQLite compatibility
    raw_data = Column(JSON, nullable=True)  # Store the full JSON for future reference
    
    is_active = Column(Boolean, default=True)  # Flag to mark if the job is still active
    
    # Relationships
    roles = relationship("Role", secondary=job_roles, back_populates="jobs")
    
    __table_args__ = (
        UniqueConstraint('job_id', 'company', name='uix_job_company'),
    )

class Role(Base):
    """Role categories for jobs"""
    __tablename__ = 'roles'
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    
    # Relationships
    jobs = relationship("Job", secondary=job_roles, back_populates="roles")

class ScraperRun(Base):
    """Records of scraper execution runs"""
    __tablename__ = 'scraper_runs'
    
    id = Column(Integer, primary_key=True, index=True)
    scraper_name = Column(String(100), nullable=False)
    start_time = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    end_time = Column(DateTime)
    status = Column(String(50))  # success, partial, empty, unavailable, skipped, failure, interrupted
    jobs_added = Column(Integer, default=0)
    jobs_updated = Column(Integer, default=0)
    error_message = Column(Text)

class User(Base):
    """User account information for authentication and authorization"""
    __tablename__ = 'users'
    
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(Enum(UserRole), default=UserRole.REGULAR, nullable=False)
    registration_date = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_login = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)
    
    # Relationships
    tracked_jobs = relationship("UserJob", back_populates="user")

class UserJob(Base):
    """Tracks user's job application status"""
    __tablename__ = 'user_jobs'
    
    user_id = Column(Integer, ForeignKey('users.id'), primary_key=True)
    job_id = Column(Integer, ForeignKey('jobs.id'), primary_key=True)
    is_applied = Column(Boolean, default=False)
    date_saved = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    date_updated = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Relationships
    user = relationship("User", back_populates="tracked_jobs")
    job = relationship("Job")
    
    __table_args__ = (
        UniqueConstraint('user_id', 'job_id', name='uix_user_job'),
    )
