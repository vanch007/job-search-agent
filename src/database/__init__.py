"""
数据库模块
"""

from .job_db import JobDatabase, get_job_db
from .unified_db import UnifiedDatabase, get_unified_db
from .models import ResumeModel, ScrapeTaskModel, JobModel, MatchResultModel

__all__ = [
    "JobDatabase", "get_job_db",
    "UnifiedDatabase", "get_unified_db",
    "ResumeModel", "ScrapeTaskModel", "JobModel", "MatchResultModel",
]
