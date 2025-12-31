"""
统一数据库管理类
提供所有数据的 CRUD 操作
"""

import json
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Any
from contextlib import contextmanager

from sqlalchemy.orm import Session
from sqlalchemy import and_, or_, func

from .models import (
    init_database, Base,
    ResumeModel, ScrapeTaskModel, JobModel, MatchResultModel, InterviewTipsModel
)


class UnifiedDatabase:
    """
    统一数据库管理类
    
    功能：
    1. 简历管理 (CRUD)
    2. 采集任务管理
    3. 岗位管理（含查重）
    4. 匹配结果管理
    5. 统计分析
    """
    
    def __init__(self, db_path: str):
        """
        初始化数据库连接
        
        Args:
            db_path: 数据库文件路径
        """
        self.db_path = db_path
        self.SessionFactory = init_database(db_path)
    
    @contextmanager
    def session_scope(self):
        """提供事务管理的 session 上下文"""
        session = self.SessionFactory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
    
    # ==================== 简历管理 ====================
    
    def save_resume(self, resume_data: Dict) -> str:
        """
        保存或更新简历
        
        Args:
            resume_data: 简历数据字典
        
        Returns:
            简历 ID
        """
        with self.session_scope() as session:
            resume_id = resume_data.get("id")
            existing = session.query(ResumeModel).filter_by(id=resume_id).first()
            
            if existing:
                existing.filename = resume_data.get("filename")
                existing.raw_text = resume_data.get("raw_text")
                existing.profile = resume_data.get("profile")
                existing.updated_at = datetime.now()
            else:
                resume = ResumeModel(
                    id=resume_id,
                    filename=resume_data.get("filename"),
                    raw_text=resume_data.get("raw_text"),
                    profile=resume_data.get("profile"),
                )
                session.add(resume)
            
            return resume_id
    
    def get_resume(self, resume_id: str) -> Optional[Dict]:
        """获取简历"""
        with self.session_scope() as session:
            resume = session.query(ResumeModel).filter_by(id=resume_id).first()
            return resume.to_dict() if resume else None
    
    def list_resumes(self) -> List[Dict]:
        """列出所有简历"""
        with self.session_scope() as session:
            resumes = session.query(ResumeModel).order_by(ResumeModel.updated_at.desc()).all()
            return [r.to_dict() for r in resumes]
    
    def delete_resume(self, resume_id: str) -> bool:
        """删除简历及其关联的匹配结果"""
        with self.session_scope() as session:
            # 先删除关联的匹配结果（避免外键约束错误）
            session.query(MatchResultModel).filter_by(resume_id=resume_id).delete(synchronize_session=False)
            
            # 再删除简历
            resume = session.query(ResumeModel).filter_by(id=resume_id).first()
            if resume:
                session.delete(resume)
                return True
            return False
    
    def save_comprehensive_suggestion(self, resume_id: str, suggestion: str) -> bool:
        """保存综合简历优化建议"""
        from datetime import datetime
        with self.session_scope() as session:
            resume = session.query(ResumeModel).filter_by(id=resume_id).first()
            if resume:
                resume.comprehensive_suggestion = suggestion
                resume.suggestion_updated_at = datetime.now()
                return True
            return False
    
    def get_comprehensive_suggestion(self, resume_id: str) -> Optional[str]:
        """获取综合简历优化建议"""
        with self.session_scope() as session:
            resume = session.query(ResumeModel).filter_by(id=resume_id).first()
            return resume.comprehensive_suggestion if resume else None
    
    # ==================== 采集任务管理 ====================
    
    def create_scrape_task(self, task_data: Dict) -> int:
        """创建采集任务"""
        with self.session_scope() as session:
            task = ScrapeTaskModel(
                resume_id=task_data.get("resume_id"),
                task_name=task_data.get("task_name"),
                keywords=task_data.get("keywords", []),
                platforms=task_data.get("platforms", []),
                locations=task_data.get("locations", []),
                status="pending",
            )
            session.add(task)
            session.flush()
            return task.id
    
    def update_scrape_task(self, task_id: int, updates: Dict) -> bool:
        """更新采集任务"""
        with self.session_scope() as session:
            task = session.query(ScrapeTaskModel).filter_by(id=task_id).first()
            if not task:
                return False
            
            for key, value in updates.items():
                if hasattr(task, key):
                    setattr(task, key, value)
            
            if updates.get("status") == "completed":
                task.completed_at = datetime.now()
            
            return True
    
    def get_scrape_task(self, task_id: int) -> Optional[Dict]:
        """获取采集任务"""
        with self.session_scope() as session:
            task = session.query(ScrapeTaskModel).filter_by(id=task_id).first()
            return task.to_dict() if task else None
    
    def list_scrape_tasks(self, resume_id: str = None) -> List[Dict]:
        """列出采集任务"""
        with self.session_scope() as session:
            query = session.query(ScrapeTaskModel)
            if resume_id:
                query = query.filter_by(resume_id=resume_id)
            tasks = query.order_by(ScrapeTaskModel.created_at.desc()).all()
            return [t.to_dict() for t in tasks]
    
    # ==================== 岗位管理 ====================
    
    def save_job(self, job_data: Dict, task_name: str = None) -> str:
        """
        保存岗位（支持查重和更新）
        
        Args:
            job_data: 岗位数据
            task_name: 任务名称
        
        Returns:
            岗位 ID
        """
        with self.session_scope() as session:
            job_id = job_data.get("id")
            existing = session.query(JobModel).filter_by(id=job_id).first()
            
            if existing:
                # 更新已有岗位
                existing.last_seen = datetime.now()
                existing.seen_count += 1
                # 更新描述（如果有更详细的）
                if job_data.get("description") and not existing.description:
                    existing.description = job_data.get("description")
                # 更新评分（如果有新评分）
                if job_data.get("match_score") is not None:
                    existing.match_score = job_data.get("match_score")
                    existing.match_status = job_data.get("match_status")
                return job_id
            else:
                # 创建新岗位
                job = JobModel(
                    id=job_id,
                    platform=job_data.get("platform"),
                    title=job_data.get("title"),
                    company=job_data.get("company"),
                    location=job_data.get("location"),
                    salary=job_data.get("salary"),
                    salary_min=job_data.get("salary_min"),
                    salary_max=job_data.get("salary_max"),
                    experience=job_data.get("experience"),
                    education=job_data.get("education"),
                    description=job_data.get("description"),
                    requirements=job_data.get("requirements", []),
                    benefits=job_data.get("benefits", []),
                    company_size=job_data.get("company_size"),
                    company_type=job_data.get("company_type"),
                    industry=job_data.get("industry"),
                    url=job_data.get("url"),
                    hr_name=job_data.get("hr_name"),
                    hr_title=job_data.get("hr_title"),
                    status=job_data.get("status", "new"),
                    task_name=task_name or job_data.get("task_name"),
                    match_score=job_data.get("match_score"),
                    match_status=job_data.get("match_status"),
                )
                session.add(job)
                return job_id
    
    def save_jobs_batch(self, jobs: List[Dict], task_name: str = None) -> int:
        """批量保存岗位"""
        saved_count = 0
        for job_data in jobs:
            self.save_job(job_data, task_name)
            saved_count += 1
        return saved_count
    
    def job_exists(self, job_id: str) -> bool:
        """检查岗位是否已存在（查重）"""
        with self.session_scope() as session:
            return session.query(JobModel).filter_by(id=job_id).first() is not None
    
    def get_job(self, job_id: str) -> Optional[Dict]:
        """获取岗位"""
        with self.session_scope() as session:
            job = session.query(JobModel).filter_by(id=job_id).first()
            return job.to_dict() if job else None
    
    def update_job_status(self, job_id: str, status: str) -> bool:
        """更新岗位状态"""
        with self.session_scope() as session:
            job = session.query(JobModel).filter_by(id=job_id).first()
            if job:
                job.status = status
                return True
            return False
    
    def list_jobs(
        self,
        platform: str = None,
        status: str = None,
        task_name: str = None,
        keyword: str = None,
        location: str = None,  # 工作地点筛选
        show_hidden: bool = False,
        has_match: bool = None,
        has_description: bool = None,  # 新增：是否有详情
        only_relevant: bool = None,  # 只显示相关岗位 (status="relevant")
        resume_id: str = None,  # 指定简历ID来筛选匹配
        sort_by: str = None,  # "score", "date", "company"
        limit: int = 100,
        offset: int = 0,
    ) -> List[Dict]:
        """
        查询岗位列表
        
        Args:
            platform: 平台筛选 (boss/liepin/zhaopin)
            status: 状态筛选
            task_name: 任务名称筛选
            keyword: 关键词搜索（标题/公司）
            location: 工作地点筛选
            show_hidden: 是否显示隐藏的岗位
            has_match: True=只显示已匹配, False=只显示未匹配, None=全部
            has_description: True=只显示有详情, False=只显示无详情, None=全部
            only_relevant: True=只显示相关岗位, False=显示所有岗位, None=不过滤
            resume_id: 指定简历ID来筛选匹配状态
            sort_by: 排序方式 (score/date/company)
            limit: 返回数量限制
            offset: 偏移量
        """
        with self.session_scope() as session:
            # 第一步：获取每个分组的代表岗位ID
            # 代表岗位定义：无group_id的岗位，或者每个group_id中最早创建的岗位
            from sqlalchemy import func as sqlfunc
            
            # 获取有分组的代表岗位ID（每个group_id取一个）
            group_representative_subq = session.query(
                sqlfunc.min(JobModel.id).label("rep_id")
            ).filter(
                JobModel.group_id != None
            ).group_by(JobModel.group_id).subquery()
            
            # 主查询：只选择代表岗位
            query = session.query(JobModel).filter(
                or_(
                    JobModel.group_id == None,  # 无分组的岗位
                    JobModel.id.in_(session.query(group_representative_subq.c.rep_id))  # 有分组的代表岗位
                )
            )
            
            # 默认不显示隐藏的岗位
            if not show_hidden:
                query = query.filter(or_(JobModel.hidden == 0, JobModel.hidden == None))
            
            if platform:
                query = query.filter(JobModel.platform == platform)
            if status:
                query = query.filter(JobModel.status == status)
            if task_name:
                query = query.filter(JobModel.task_name == task_name)
            if keyword:
                keyword_filter = f"%{keyword}%"
                query = query.filter(
                    or_(
                        JobModel.title.ilike(keyword_filter),
                        JobModel.company.ilike(keyword_filter)
                    )
                )
            
            # 工作地点筛选（模糊匹配）
            if location:
                location_filter = f"%{location}%"
                query = query.filter(JobModel.location.ilike(location_filter))
            
            # 只显示相关岗位（过滤掉 irrelevant 状态的岗位）
            if only_relevant is True:
                query = query.filter(or_(JobModel.status == "relevant", JobModel.status == "new"))
            elif only_relevant is False:
                # 显示所有，包括不相关的
                pass
            
            # 使用 SQL 子查询实现 has_match 筛选
            if has_match is not None:
                matched_subquery = session.query(MatchResultModel.job_id)
                if resume_id:
                    matched_subquery = matched_subquery.filter(MatchResultModel.resume_id == resume_id)
                
                if has_match is True:
                    query = query.filter(JobModel.id.in_(matched_subquery))
                else:
                    query = query.filter(~JobModel.id.in_(matched_subquery))
            
            # 是否有详情筛选
            if has_description is True:
                query = query.filter(JobModel.description != None, JobModel.description != "")
            elif has_description is False:
                query = query.filter(or_(JobModel.description == None, JobModel.description == ""))
            
            # 获取结果（分页在所有筛选之后）
            jobs = query.order_by(JobModel.last_seen.desc()).offset(offset).limit(limit).all()
            job_dicts = [j.to_dict() for j in jobs]
            
            # 获取重复岗位计数（每个分组的成员数）
            group_counts = {}
            if job_dicts:
                group_ids = [j.get("group_id") for j in job_dicts if j.get("group_id")]
                if group_ids:
                    count_results = session.query(
                        JobModel.group_id, sqlfunc.count(JobModel.id)
                    ).filter(
                        JobModel.group_id.in_(group_ids)
                    ).group_by(JobModel.group_id).all()
                    group_counts = {gid: cnt for gid, cnt in count_results}
            
            # 获取所有岗位的匹配信息
            job_ids = [j.get("id") for j in job_dicts]
            match_info = {}
            
            if job_ids:
                match_query = session.query(MatchResultModel).filter(
                    MatchResultModel.job_id.in_(job_ids)
                )
                if resume_id:
                    match_query = match_query.filter(MatchResultModel.resume_id == resume_id)
                match_results = match_query.all()
                
                for mr in match_results:
                    match_info[mr.job_id] = {
                        "score": mr.score,
                        "match_level": mr.match_level,
                        "reasons": mr.reasons,
                        "gaps": mr.gaps
                    }
            
            # 添加匹配信息和重复计数到结果
            for job in job_dicts:
                job_id = job["id"]
                group_id = job.get("group_id")
                
                # 匹配信息
                if job_id in match_info:
                    job["match_score"] = match_info[job_id]["score"]
                    job["match_level"] = match_info[job_id]["match_level"]
                    job["match_reasons"] = match_info[job_id]["reasons"]
                    job["match_gaps"] = match_info[job_id]["gaps"]
                    job["has_match"] = True
                else:
                    job["match_score"] = None
                    job["has_match"] = False
                
                # 重复岗位计数
                if group_id and group_id in group_counts:
                    job["duplicate_count"] = group_counts[group_id] - 1
                else:
                    job["duplicate_count"] = 0
            
            # 排序
            if sort_by == "score":
                job_dicts.sort(key=lambda x: x.get("match_score") or 0, reverse=True)
            elif sort_by == "company":
                job_dicts.sort(key=lambda x: x.get("company", ""))
            
            return job_dicts
    
    def delete_job(self, job_id: str) -> bool:
        """删除岗位"""
        with self.session_scope() as session:
            job = session.query(JobModel).filter_by(id=job_id).first()
            if job:
                session.delete(job)
                return True
            return False
    
    def clear_jobs(self, platform: str = None, task_name: str = None) -> int:
        """清空岗位"""
        with self.session_scope() as session:
            query = session.query(JobModel)
            if platform:
                query = query.filter(JobModel.platform == platform)
            if task_name:
                query = query.filter(JobModel.task_name == task_name)
            
            count = query.count()
            query.delete(synchronize_session=False)
            return count
    
    def hide_job(self, job_id: str) -> bool:
        """
        隐藏岗位（软删除，保留数据用于跳过重复采集）
        
        Args:
            job_id: 岗位ID
        
        Returns:
            是否成功
        """
        with self.session_scope() as session:
            job = session.query(JobModel).filter_by(id=job_id).first()
            if job:
                job.hidden = 1
                return True
            return False
    
    def hide_jobs_batch(self, job_ids: List[str]) -> int:
        """
        批量隐藏岗位
        
        Args:
            job_ids: 岗位ID列表
        
        Returns:
            隐藏的数量
        """
        with self.session_scope() as session:
            count = session.query(JobModel).filter(
                JobModel.id.in_(job_ids)
            ).update({JobModel.hidden: 1}, synchronize_session=False)
            return count
    
    def unhide_job(self, job_id: str) -> bool:
        """恢复隐藏的岗位"""
        with self.session_scope() as session:
            job = session.query(JobModel).filter_by(id=job_id).first()
            if job:
                job.hidden = 0
                return True
            return False
    
    def get_matched_job_ids(self, resume_id: str) -> set:
        """
        获取指定简历已匹配过的所有岗位ID
        
        Args:
            resume_id: 简历ID
        
        Returns:
            已匹配的岗位ID集合
        """
        with self.session_scope() as session:
            results = session.query(MatchResultModel.job_id).filter(
                MatchResultModel.resume_id == resume_id
            ).all()
            return {r[0] for r in results}
    
    def get_companies_with_multi_jobs(self, only_relevant: bool = True) -> List[Dict]:
        """
        获取有多个岗位的公司列表（用于 LLM 去重）
        
        Args:
            only_relevant: 是否只统计相关岗位 (status=relevant/new)
        
        Returns:
            [{"company": "公司名", "job_count": 数量}, ...]
        """
        with self.session_scope() as session:
            query = session.query(
                JobModel.company,
                func.count(JobModel.id).label("job_count")
            ).filter(
                or_(JobModel.hidden == 0, JobModel.hidden == None),
                JobModel.group_id == None  # 只筛选未分组的
            )
            
            # 只统计相关岗位
            if only_relevant:
                query = query.filter(or_(JobModel.status == "relevant", JobModel.status == "new"))
            
            results = query.group_by(JobModel.company).having(
                func.count(JobModel.id) > 1
            ).all()
            
            return [{"company": r[0], "job_count": r[1]} for r in results]
    
    def get_jobs_by_company(self, company: str, only_relevant: bool = True) -> List[Dict]:
        """
        获取指定公司的所有岗位
        
        Args:
            company: 公司名称
            only_relevant: 是否只返回相关岗位
        
        Returns:
            岗位列表
        """
        with self.session_scope() as session:
            query = session.query(JobModel).filter(
                JobModel.company == company,
                or_(JobModel.hidden == 0, JobModel.hidden == None)
            )
            
            if only_relevant:
                query = query.filter(or_(JobModel.status == "relevant", JobModel.status == "new"))
            
            jobs = query.all()
            return [j.to_dict() for j in jobs]
    
    def update_job_groups(self, groups: List[Dict]) -> int:
        """
        批量更新岗位分组（LLM 去重结果）
        
        Args:
            groups: [{"representative_id": "主ID", "duplicate_ids": ["重复ID"], "group_id": "分组ID"}]
        
        Returns:
            更新的岗位数量
        """
        import hashlib
        
        with self.session_scope() as session:
            updated = 0
            for group in groups:
                representative_id = group.get("representative_id")
                duplicate_ids = group.get("duplicate_ids", [])
                
                # 生成分组ID
                group_id = group.get("group_id") or hashlib.md5(
                    representative_id.encode()
                ).hexdigest()[:16]
                
                # 更新主岗位和重复岗位的 group_id
                all_ids = [representative_id] + duplicate_ids
                count = session.query(JobModel).filter(
                    JobModel.id.in_(all_ids)
                ).update({JobModel.group_id: group_id}, synchronize_session=False)
                updated += count
            
            return updated
    
    # ==================== 匹配结果管理 ====================
    
    def save_match_result(self, result_data: Dict) -> int:
        """
        保存匹配结果（更新或插入）
        
        Args:
            result_data: 匹配结果数据
        
        Returns:
            匹配结果 ID
        """
        with self.session_scope() as session:
            resume_id = result_data.get("resume_id")
            job_id = result_data.get("job_id")
            
            # 检查是否已存在
            existing = session.query(MatchResultModel).filter_by(
                resume_id=resume_id, job_id=job_id
            ).first()
            
            if existing:
                # 更新
                existing.score = result_data.get("score")
                existing.match_level = result_data.get("match_level")
                existing.reasons = result_data.get("reasons", [])
                existing.gaps = result_data.get("gaps", [])
                existing.highlights = result_data.get("highlights", [])
                existing.recommendation = result_data.get("recommendation")
                existing.resume_suggestions = result_data.get("resume_suggestions")
                existing.dimensions = result_data.get("dimensions", {})
                existing.created_at = datetime.now()
                return existing.id
            else:
                # 新建
                result = MatchResultModel(
                    resume_id=resume_id,
                    job_id=job_id,
                    score=result_data.get("score"),
                    match_level=result_data.get("match_level"),
                    reasons=result_data.get("reasons", []),
                    gaps=result_data.get("gaps", []),
                    highlights=result_data.get("highlights", []),
                    recommendation=result_data.get("recommendation"),
                    resume_suggestions=result_data.get("resume_suggestions"),
                    dimensions=result_data.get("dimensions", {}),
                )
                session.add(result)
                session.flush()
                return result.id
    
    def save_match_results_batch(self, results: List[Dict], resume_id: str) -> int:
        """批量保存匹配结果"""
        saved_count = 0
        for result in results:
            result["resume_id"] = resume_id
            self.save_match_result(result)
            saved_count += 1
        return saved_count
    
    def list_match_results(
        self,
        resume_id: str = None,
        min_score: int = None,
        match_level: str = None,
        limit: int = 100,
    ) -> List[Dict]:
        """查询匹配结果"""
        with self.session_scope() as session:
            query = session.query(MatchResultModel)
            
            if resume_id:
                query = query.filter(MatchResultModel.resume_id == resume_id)
            if min_score is not None:
                query = query.filter(MatchResultModel.score >= min_score)
            if match_level:
                query = query.filter(MatchResultModel.match_level == match_level)
            
            results = query.order_by(MatchResultModel.score.desc()).limit(limit).all()
            return [r.to_dict() for r in results]
    
    def get_best_matches(self, resume_id: str, top_n: int = 10) -> List[Dict]:
        """获取最佳匹配岗位"""
        return self.list_match_results(resume_id=resume_id, limit=top_n)
    
    # ==================== 统计分析 ====================
    
    def get_stats(self) -> Dict:
        """获取总体统计信息"""
        with self.session_scope() as session:
            stats = {
                "resumes": {
                    "total": session.query(ResumeModel).count()
                },
                "jobs": {
                    "total": session.query(JobModel).count(),
                    "by_platform": {},
                    "by_status": {},
                },
                "matches": {
                    "total": session.query(MatchResultModel).count(),
                    "by_level": {},
                },
                "tasks": {
                    "total": session.query(ScrapeTaskModel).count(),
                    "by_status": {},
                }
            }
            
            # 按平台统计岗位
            platform_counts = session.query(
                JobModel.platform, func.count(JobModel.id)
            ).group_by(JobModel.platform).all()
            stats["jobs"]["by_platform"] = dict(platform_counts)
            
            # 按状态统计岗位
            status_counts = session.query(
                JobModel.status, func.count(JobModel.id)
            ).group_by(JobModel.status).all()
            stats["jobs"]["by_status"] = dict(status_counts)
            
            # 按匹配等级统计
            level_counts = session.query(
                MatchResultModel.match_level, func.count(MatchResultModel.id)
            ).group_by(MatchResultModel.match_level).all()
            stats["matches"]["by_level"] = dict(level_counts)
            
            # 按任务状态统计
            task_status_counts = session.query(
                ScrapeTaskModel.status, func.count(ScrapeTaskModel.id)
            ).group_by(ScrapeTaskModel.status).all()
            stats["tasks"]["by_status"] = dict(task_status_counts)
            
            return stats
    
    def get_job_history_record(self, job_id: str) -> Optional[Dict]:
        """
        获取岗位历史记录（兼容旧接口）
        
        Returns:
            包含 status, first_seen, last_seen, seen_count 的字典
        """
        job = self.get_job(job_id)
        if job:
            return {
                "title": job.get("title"),
                "company": job.get("company"),
                "platform": job.get("platform"),
                "status": job.get("status"),
                "task_name": job.get("task_name"),
                "first_seen": job.get("first_seen"),
                "last_seen": job.get("last_seen"),
                "seen_count": job.get("seen_count"),
            }
        return None
    
    def record_job_seen(
        self,
        job_id: str,
        title: str,
        company: str,
        platform: str,
        status: str,
        task_name: str,
    ) -> None:
        """
        记录岗位被看到（兼容旧 JobHistoryManager 接口）
        """
        job_data = {
            "id": job_id,
            "title": title,
            "company": company,
            "platform": platform,
            "status": status,
            "url": "",
        }
        self.save_job(job_data, task_name)
        if status:
            self.update_job_status(job_id, status)
    
    # ==================== 面试建议管理 ====================
    
    def save_interview_tips(
        self,
        resume_id: str,
        job_id: str,
        tips: Dict[str, Any]
    ) -> int:
        """
        保存面试建议（更新或插入）
        
        Args:
            resume_id: 简历ID
            job_id: 岗位ID
            tips: 面试建议内容
        
        Returns:
            记录ID
        """
        from datetime import datetime
        with self.session_scope() as session:
            existing = session.query(InterviewTipsModel).filter_by(
                resume_id=resume_id, job_id=job_id
            ).first()
            
            if existing:
                existing.tips = tips
                existing.generated_at = datetime.now()
                return existing.id
            else:
                record = InterviewTipsModel(
                    resume_id=resume_id,
                    job_id=job_id,
                    tips=tips
                )
                session.add(record)
                session.flush()
                return record.id
    
    def get_interview_tips(self, resume_id: str, job_id: str) -> Optional[Dict[str, Any]]:
        """获取面试建议"""
        with self.session_scope() as session:
            record = session.query(InterviewTipsModel).filter_by(
                resume_id=resume_id, job_id=job_id
            ).first()
            return record.to_dict() if record else None
    
    def list_interview_tips(self, resume_id: str) -> List[Dict[str, Any]]:
        """获取某份简历的所有面试建议"""
        with self.session_scope() as session:
            records = session.query(InterviewTipsModel).filter_by(
                resume_id=resume_id
            ).order_by(InterviewTipsModel.generated_at.desc()).all()
            return [r.to_dict() for r in records]
    
    def delete_interview_tips(self, resume_id: str, job_id: str) -> bool:
        """删除面试建议"""
        with self.session_scope() as session:
            record = session.query(InterviewTipsModel).filter_by(
                resume_id=resume_id, job_id=job_id
            ).first()
            if record:
                session.delete(record)
                return True
            return False


# ==================== 全局单例 ====================

_unified_db: Optional[UnifiedDatabase] = None


def get_unified_db() -> UnifiedDatabase:
    """获取统一数据库单例"""
    global _unified_db
    if _unified_db is None:
        from src.config import DATABASE_PATH
        _unified_db = UnifiedDatabase(str(DATABASE_PATH))
    return _unified_db


def reset_unified_db():
    """重置数据库单例（用于测试）"""
    global _unified_db
    _unified_db = None
