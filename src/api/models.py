"""
API Pydantic 数据模型
"""

from typing import List, Optional
from pydantic import BaseModel


class TaskCreate(BaseModel):
    """创建任务请求"""
    task_name: str
    keywords: List[str]
    location: Optional[str] = None
    platforms: List[str] = ["boss", "liepin", "zhaopin"]
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    experience_years: Optional[str] = None
    education: Optional[str] = None
    max_pages: int = 3
    cron: Optional[str] = None
    description: Optional[str] = None
    # 智能过滤配置
    enable_filter: bool = True
    filter_threshold: float = 0.5
    fetch_details: bool = True
    # 简历关联（第三阶段新增）
    resume_id: Optional[str] = None  # 关联简历ID，启用简历感知采集


class TaskUpdate(BaseModel):
    """更新任务请求"""
    name: Optional[str] = None
    enabled: Optional[bool] = None
    keywords: Optional[List[str]] = None
    location: Optional[str] = None
    locations: Optional[List[str]] = None
    platforms: Optional[List[str]] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    max_pages: Optional[int] = None
    cron: Optional[str] = None
    resume_id: Optional[str] = None  # 关联简历ID


class TaskRunOptions(BaseModel):
    """任务运行选项"""
    headless: bool = False


class ResumeInput(BaseModel):
    """简历文本输入"""
    text: str
    name: Optional[str] = None


class SearchRequest(BaseModel):
    """搜索请求"""
    keywords: List[str]
    location: Optional[str] = None
    platforms: List[str] = ["boss"]
    max_pages: int = 2
    enable_filter: bool = True
    filter_threshold: float = 0.5
    fetch_details: bool = True
    # 简历关联（第三阶段新增）
    resume_id: Optional[str] = None  # 关联简历ID，启用简历感知采集


class BatchHideRequest(BaseModel):
    """批量隐藏请求"""
    job_ids: List[str]

