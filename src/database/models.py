"""
统一数据库 ORM 模型定义
使用 SQLAlchemy 定义所有表结构
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from sqlalchemy import (
    create_engine, Column, Integer, String, Text, DateTime,
    ForeignKey, JSON, Float, UniqueConstraint, Index
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from sqlalchemy.sql import func

Base = declarative_base()


class ResumeModel(Base):
    """简历表"""
    __tablename__ = "resumes"
    
    id = Column(String(64), primary_key=True)
    filename = Column(String(256))
    raw_text = Column(Text)
    profile = Column(JSON)  # 解析后的简历信息
    comprehensive_suggestion = Column(Text)  # 综合简历优化建议
    suggestion_updated_at = Column(DateTime)  # 建议更新时间
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # 关联（添加级联删除）
    scrape_tasks = relationship("ScrapeTaskModel", back_populates="resume", cascade="all, delete-orphan")
    match_results = relationship("MatchResultModel", back_populates="resume", cascade="all, delete-orphan")
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "raw_text": self.raw_text,
            "profile": self.profile,
            "comprehensive_suggestion": self.comprehensive_suggestion,
            "suggestion_updated_at": self.suggestion_updated_at.isoformat() if self.suggestion_updated_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ScrapeTaskModel(Base):
    """采集任务表"""
    __tablename__ = "scrape_tasks"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    resume_id = Column(String(64), ForeignKey("resumes.id"), nullable=True)
    task_name = Column(String(128), nullable=False)
    keywords = Column(JSON)  # ["关键词1", "关键词2"]
    platforms = Column(JSON)  # ["boss", "liepin", "zhaopin"]
    locations = Column(JSON)  # ["城市1", "城市2"]
    status = Column(String(32), default="pending")  # pending/running/completed/failed
    jobs_found = Column(Integer, default=0)
    jobs_relevant = Column(Integer, default=0)
    created_at = Column(DateTime, default=func.now())
    completed_at = Column(DateTime)
    
    # 关联
    resume = relationship("ResumeModel", back_populates="scrape_tasks")
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "resume_id": self.resume_id,
            "task_name": self.task_name,
            "keywords": self.keywords,
            "platforms": self.platforms,
            "locations": self.locations,
            "status": self.status,
            "jobs_found": self.jobs_found,
            "jobs_relevant": self.jobs_relevant,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }


class JobModel(Base):
    """岗位表（合并原 job + job_history）"""
    __tablename__ = "jobs"
    
    id = Column(String(256), primary_key=True)  # 平台_原始ID
    platform = Column(String(32), nullable=False, index=True)  # boss/liepin/zhaopin
    title = Column(String(256), nullable=False)
    company = Column(String(256), nullable=False)
    location = Column(String(128))
    salary = Column(String(64))
    salary_min = Column(Integer)
    salary_max = Column(Integer)
    experience = Column(String(64))
    education = Column(String(64))
    description = Column(Text)
    requirements = Column(JSON)  # ["要求1", "要求2"]
    benefits = Column(JSON)  # ["福利1", "福利2"]
    company_size = Column(String(64))
    company_type = Column(String(64))
    industry = Column(String(128))
    url = Column(Text)
    hr_name = Column(String(64))
    hr_title = Column(String(64))
    
    # 历史记录字段（原 job_history.json）
    status = Column(String(32), default="new")  # new/relevant/irrelevant/applied/rejected
    hidden = Column(Integer, default=0)  # 0=显示, 1=隐藏（软删除，保留用于跳过重复采集）
    group_id = Column(String(64), index=True)  # LLM 去重分组ID，同组岗位为同一职位的不同来源
    task_name = Column(String(128), index=True)
    first_seen = Column(DateTime, default=func.now())
    last_seen = Column(DateTime, default=func.now())
    seen_count = Column(Integer, default=1)
    
    # 采集时快速评分字段
    match_score = Column(Integer)  # 快速匹配评分 0-100
    match_status = Column(String(32))  # high_match / medium_match / low_match
    
    created_at = Column(DateTime, default=func.now())
    
    # 关联
    match_results = relationship("MatchResultModel", back_populates="job")
    
    # 索引
    __table_args__ = (
        Index("ix_jobs_platform_status", "platform", "status"),
        Index("ix_jobs_company", "company"),
    )
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "platform": self.platform,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "salary": self.salary,
            "salary_min": self.salary_min,
            "salary_max": self.salary_max,
            "experience": self.experience,
            "education": self.education,
            "description": self.description,
            "requirements": self.requirements,
            "benefits": self.benefits,
            "company_size": self.company_size,
            "company_type": self.company_type,
            "industry": self.industry,
            "url": self.url,
            "hr_name": self.hr_name,
            "hr_title": self.hr_title,
            "status": self.status,
            "hidden": self.hidden,
            "group_id": self.group_id,
            "task_name": self.task_name,
            "first_seen": self.first_seen.isoformat() if self.first_seen else None,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "seen_count": self.seen_count,
            "match_score": self.match_score,
            "match_status": self.match_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class MatchResultModel(Base):
    """匹配结果表"""
    __tablename__ = "match_results"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    resume_id = Column(String(64), ForeignKey("resumes.id"), nullable=False, index=True)
    job_id = Column(String(256), ForeignKey("jobs.id"), nullable=False, index=True)
    score = Column(Integer, nullable=False)  # 0-100
    match_level = Column(String(32))  # 高度匹配/中度匹配/低度匹配/不匹配
    reasons = Column(JSON)  # ["原因1", "原因2"]
    gaps = Column(JSON)  # ["不足1", "不足2"]
    highlights = Column(JSON)  # ["亮点1", "亮点2"]
    recommendation = Column(String(64))
    resume_suggestions = Column(Text)
    dimensions = Column(JSON)  # 详细评分维度
    created_at = Column(DateTime, default=func.now())
    
    # 关联
    resume = relationship("ResumeModel", back_populates="match_results")
    job = relationship("JobModel", back_populates="match_results")
    
    # 唯一约束：同一简历对同一岗位只有一个匹配结果
    __table_args__ = (
        UniqueConstraint("resume_id", "job_id", name="uq_resume_job"),
    )
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "resume_id": self.resume_id,
            "job_id": self.job_id,
            "score": self.score,
            "match_level": self.match_level,
            "reasons": self.reasons,
            "gaps": self.gaps,
            "highlights": self.highlights,
            "recommendation": self.recommendation,
            "resume_suggestions": self.resume_suggestions,
            "dimensions": self.dimensions,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "job": self.job.to_dict() if self.job else None,
        }


class InterviewTipsModel(Base):
    """面试建议表"""
    __tablename__ = "interview_tips"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    resume_id = Column(String(64), ForeignKey("resumes.id"), nullable=False, index=True)
    job_id = Column(String(256), ForeignKey("jobs.id"), nullable=False, index=True)
    tips = Column(JSON)  # 完整的面试建议 JSON
    generated_at = Column(DateTime, default=func.now())
    
    # 唯一约束：同一简历对同一岗位只有一个面试建议
    __table_args__ = (
        UniqueConstraint("resume_id", "job_id", name="uq_interview_resume_job"),
    )
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "resume_id": self.resume_id,
            "job_id": self.job_id,
            "tips": self.tips,
            "generated_at": self.generated_at.isoformat() if self.generated_at else None,
        }


def init_database(db_path: str) -> sessionmaker:
    """
    初始化数据库，创建所有表
    
    Args:
        db_path: 数据库文件路径
    
    Returns:
        Session 工厂
    """
    engine = create_engine(f"sqlite:///{db_path}", echo=False)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)
