"""
岗位数据库管理器
提供统一的岗位CRUD操作，支持按平台/关键词管理
"""

import json
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from src.config import JOBS_DIR


class JobDatabase:
    """岗位数据库管理器
    
    功能：
    1. 加载/保存岗位数据
    2. 按ID删除岗位
    3. 统计信息
    4. 数据清理
    """
    
    def __init__(self, jobs_dir: Path = None):
        self.jobs_dir = jobs_dir or JOBS_DIR
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
    
    def load_all_jobs(self, platform: str = None, keyword: str = None) -> List[Dict]:
        """加载所有岗位"""
        all_jobs = []
        
        for file_path in self.jobs_dir.glob("*.jsonl"):
            # 平台筛选
            if platform and not file_path.name.startswith(platform):
                continue
            
            jobs = self._load_file(file_path)
            
            # 关键词筛选
            if keyword:
                jobs = [
                    j for j in jobs
                    if keyword.lower() in j.get("title", "").lower()
                    or keyword.lower() in j.get("company", "").lower()
                ]
            
            all_jobs.extend(jobs)
        
        return all_jobs
    
    def _load_file(self, file_path: Path) -> List[Dict]:
        """安全加载JSONL文件"""
        jobs = []
        
        if not file_path.exists():
            return jobs
        
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                        # 确保是字典类型
                        if isinstance(item, dict):
                            jobs.append(item)
                    except json.JSONDecodeError:
                        continue
        except Exception:
            pass
        
        return jobs
    
    def _save_file(self, jobs: List[Dict], file_path: Path):
        """保存岗位列表到文件"""
        with open(file_path, "w", encoding="utf-8") as f:
            for job in jobs:
                if isinstance(job, dict):
                    f.write(json.dumps(job, ensure_ascii=False) + "\n")
    
    def delete_job(self, job_id: str) -> bool:
        """删除指定ID的岗位"""
        for file_path in self.jobs_dir.glob("*.jsonl"):
            jobs = self._load_file(file_path)
            original_count = len(jobs)
            
            # 过滤掉目标岗位
            jobs = [j for j in jobs if j.get("id") != job_id]
            
            if len(jobs) < original_count:
                if jobs:
                    self._save_file(jobs, file_path)
                else:
                    file_path.unlink()
                return True
        
        return False
    
    def clear_jobs(self, platform: str = None) -> int:
        """清空岗位数据"""
        deleted_count = 0
        
        for file_path in self.jobs_dir.glob("*.jsonl"):
            if platform and not file_path.name.startswith(platform):
                continue
            file_path.unlink()
            deleted_count += 1
        
        return deleted_count
    
    def clear_history(self) -> bool:
        """清空采集历史"""
        history_file = self.jobs_dir / "job_history.json"
        if history_file.exists():
            history_file.unlink()
            return True
        return False
    
    def get_stats(self) -> Dict:
        """获取统计信息"""
        stats = {
            "total_jobs": 0,
            "by_platform": {},
            "files": [],
            "history": {}
        }
        
        for file_path in self.jobs_dir.glob("*.jsonl"):
            jobs = self._load_file(file_path)
            count = len(jobs)
            stats["total_jobs"] += count
            
            # 按平台统计
            platform = file_path.stem.split("_")[0] if "_" in file_path.stem else "unknown"
            stats["by_platform"][platform] = stats["by_platform"].get(platform, 0) + count
            
            stats["files"].append({
                "name": file_path.name,
                "count": count
            })
        
        # 历史记录统计
        history_file = self.jobs_dir / "job_history.json"
        if history_file.exists():
            try:
                with open(history_file, "r", encoding="utf-8") as f:
                    history = json.load(f)
                    stats["history"]["total"] = len(history)
                    stats["history"]["relevant"] = sum(1 for h in history.values() if h.get("status") == "relevant")
                    stats["history"]["irrelevant"] = sum(1 for h in history.values() if h.get("status") == "irrelevant")
            except:
                pass
        
        return stats


# 全局单例
_job_db: Optional[JobDatabase] = None


def get_job_db() -> JobDatabase:
    """获取岗位数据库单例"""
    global _job_db
    if _job_db is None:
        _job_db = JobDatabase()
    return _job_db
