"""
岗位历史记录管理器
使用统一数据库记录所有采集过的岗位，支持去重和持续监控

注：此模块已重构为使用 UnifiedDatabase，保持原有 API 兼容
"""

from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Set
from src.utils import log_time


class JobHistoryManager:
    """岗位历史记录管理器（基于统一数据库）
    
    功能：
    1. 记录所有见过的岗位ID（不管是否相关）
    2. 支持快速查询岗位是否已采集
    3. 记录岗位状态：relevant/irrelevant/skipped
    4. 按任务名称分组统计
    
    已迁移到 UnifiedDatabase，保持 API 向后兼容
    """
    
    def __init__(self, history_file: Path = None):
        """
        初始化
        
        Args:
            history_file: 已废弃参数，保留以兼容旧代码
        """
        from src.database import get_unified_db
        self.db = get_unified_db()
        self._count = 0  # 用于计数批量保存
    
    def is_seen(self, job_id: str) -> bool:
        """
        检查岗位是否已采集过
        
        Args:
            job_id: 岗位唯一标识
            
        Returns:
            是否已见过
        """
        return self.db.job_exists(job_id)
    
    def mark_seen(
        self,
        job_id: str,
        title: str,
        company: str,
        platform: str,
        status: str = "seen",
        task_name: str = None,
        job: "Job" = None,  # 可选：完整的 Job 对象
    ):
        """
        标记岗位已见过
        
        Args:
            job_id: 岗位唯一标识
            title: 岗位标题
            company: 公司名称
            platform: 来源平台
            status: 状态 (relevant/irrelevant/skipped)
            task_name: 关联的任务名称
            job: 可选，完整的 Job 对象用于保存所有字段
        """
        if job is not None:
            # 使用完整的 Job 对象数据
            job_data = job.to_dict()
            job_data["status"] = status
        else:
            # 向后兼容：只保存基本字段
            job_data = {
                "id": job_id,
                "title": title,
                "company": company,
                "platform": platform,
                "status": status,
                "url": "",
            }
        
        self.db.save_job(job_data, task_name)
        
        # 如果有状态，更新状态
        if status:
            self.db.update_job_status(job_id, status)
        
        self._count += 1
    
    def flush(self):
        """强制保存历史记录（数据库自动保存，此方法仅打印日志）"""
        stats = self.db.get_stats()
        total = stats["jobs"]["total"]
        log_time(f"[历史] 数据库中共有 {total} 条岗位记录")
    
    def get_unseen_count(self, job_ids: list) -> int:
        """获取未见过的岗位数量"""
        return sum(1 for jid in job_ids if not self.db.job_exists(jid))
    
    def get_stats(self, task_name: str = None) -> dict:
        """
        获取统计信息
        
        Args:
            task_name: 可选，按任务过滤
            
        Returns:
            统计字典
        """
        with self.db.session_scope() as session:
            from src.database.models import JobModel
            from sqlalchemy import func
            
            query = session.query(JobModel)
            if task_name:
                query = query.filter(JobModel.task_name == task_name)
            
            total = query.count()
            relevant = query.filter(JobModel.status == "relevant").count()
            irrelevant = query.filter(JobModel.status == "irrelevant").count()
            skipped = query.filter(JobModel.status == "skipped").count()
            
            # 按平台统计
            boss_count = query.filter(JobModel.platform == "boss").count()
            liepin_count = query.filter(JobModel.platform == "liepin").count()
            zhaopin_count = query.filter(JobModel.platform == "zhaopin").count()
            
            return {
                "total": total,
                "relevant": relevant,
                "irrelevant": irrelevant,
                "skipped": skipped,
                "by_platform": {
                    "boss": boss_count,
                    "liepin": liepin_count,
                    "zhaopin": zhaopin_count,
                }
            }
    
    def clear_task_history(self, task_name: str):
        """清除指定任务的历史记录"""
        count = self.db.clear_jobs(task_name=task_name)
        log_time(f"[历史] 已清除任务 '{task_name}' 的 {count} 条记录")
    
    def get_record(self, job_id: str) -> Optional[Dict]:
        """
        获取岗位记录
        
        Args:
            job_id: 岗位ID
            
        Returns:
            岗位记录字典或 None
        """
        return self.db.get_job_history_record(job_id)


# 全局单例
_history_manager: Optional[JobHistoryManager] = None


def get_history_manager() -> JobHistoryManager:
    """获取历史记录管理器单例"""
    global _history_manager
    if _history_manager is None:
        _history_manager = JobHistoryManager()
    return _history_manager


def reset_history_manager():
    """重置单例（用于测试）"""
    global _history_manager
    _history_manager = None
