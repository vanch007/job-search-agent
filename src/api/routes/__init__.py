"""
路由模块
"""

from fastapi import APIRouter

from . import browser, platforms, tasks, resume, jobs, matches, status

__all__ = [
    "browser",
    "platforms",
    "tasks",
    "resume",
    "jobs",
    "matches",
    "status",
]
