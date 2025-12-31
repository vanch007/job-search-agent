"""
数据迁移脚本
将现有 JSON/JSONL 文件数据迁移到统一 SQLite 数据库
"""

import json
import sys
from datetime import datetime
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.config import DATA_DIR, JOBS_DIR, RESUMES_DIR, MATCHES_DIR
from src.database.unified_db import UnifiedDatabase, get_unified_db


def log(msg: str):
    """打印日志"""
    print(f"[迁移] {datetime.now().strftime('%H:%M:%S')} {msg}")


def migrate_resumes(db: UnifiedDatabase) -> int:
    """迁移简历数据"""
    log("开始迁移简历...")
    count = 0
    
    for resume_file in RESUMES_DIR.glob("*.json"):
        try:
            with open(resume_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            db.save_resume(data)
            count += 1
            log(f"  ✓ 简历 {data.get('id', resume_file.name)}")
        except Exception as e:
            log(f"  ✗ 简历 {resume_file.name} 失败: {e}")
    
    log(f"简历迁移完成: {count} 条")
    return count


def migrate_job_history(db: UnifiedDatabase) -> int:
    """迁移岗位历史记录"""
    log("开始迁移岗位历史...")
    count = 0
    
    history_file = JOBS_DIR / "job_history.json"
    if not history_file.exists():
        log("  无历史记录文件")
        return 0
    
    try:
        with open(history_file, "r", encoding="utf-8") as f:
            history = json.load(f)
        
        for job_id, record in history.items():
            job_data = {
                "id": job_id,
                "platform": record.get("platform", "unknown"),
                "title": record.get("title", ""),
                "company": record.get("company", ""),
                "status": record.get("status", "new"),
                "task_name": record.get("task_name"),
                "url": "",
            }
            
            db.save_job(job_data, record.get("task_name"))
            
            # 更新时间戳
            with db.session_scope() as session:
                from src.database.models import JobModel
                job = session.query(JobModel).filter_by(id=job_id).first()
                if job:
                    if record.get("first_seen"):
                        try:
                            job.first_seen = datetime.fromisoformat(record["first_seen"])
                        except:
                            pass
                    if record.get("last_seen"):
                        try:
                            job.last_seen = datetime.fromisoformat(record["last_seen"])
                        except:
                            pass
                    job.seen_count = record.get("seen_count", 1)
            
            count += 1
        
        log(f"岗位历史迁移完成: {count} 条")
    except Exception as e:
        log(f"  ✗ 迁移历史失败: {e}")
    
    return count


def migrate_jobs_jsonl(db: UnifiedDatabase) -> int:
    """迁移 JSONL 岗位文件"""
    log("开始迁移 JSONL 岗位文件...")
    count = 0
    skipped = 0
    
    for jsonl_file in JOBS_DIR.glob("*.jsonl"):
        log(f"  处理 {jsonl_file.name}")
        
        # 从文件名提取平台和关键词
        parts = jsonl_file.stem.split("_", 1)
        platform = parts[0] if parts else "unknown"
        task_name = parts[1] if len(parts) > 1 else jsonl_file.stem
        
        try:
            with open(jsonl_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    
                    try:
                        job_data = json.loads(line)
                        
                        # 确保有 ID
                        if not job_data.get("id"):
                            job_data["id"] = f"{platform}_{count}"
                        
                        # 确保有平台
                        if not job_data.get("platform"):
                            job_data["platform"] = platform
                        
                        # 检查是否已存在
                        if db.job_exists(job_data["id"]):
                            skipped += 1
                            continue
                        
                        db.save_job(job_data, task_name)
                        count += 1
                    except json.JSONDecodeError:
                        continue
        except Exception as e:
            log(f"    ✗ 处理失败: {e}")
    
    log(f"JSONL 岗位迁移完成: 新增 {count} 条, 跳过 {skipped} 条")
    return count


def migrate_match_results(db: UnifiedDatabase) -> int:
    """迁移匹配结果"""
    log("开始迁移匹配结果...")
    count = 0
    
    for match_file in MATCHES_DIR.glob("match_*.json"):
        try:
            with open(match_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            resume_id = data.get("resume_id")
            if not resume_id:
                # 从文件名提取
                parts = match_file.stem.split("_")
                if len(parts) >= 2:
                    resume_id = parts[1]
            
            results = data.get("results", [])
            for item in results:
                job_data = item.get("job", {})
                
                # 确保岗位存在
                if job_data.get("id"):
                    if not db.job_exists(job_data["id"]):
                        db.save_job(job_data)
                    
                    # 保存匹配结果
                    result_data = {
                        "resume_id": resume_id,
                        "job_id": job_data["id"],
                        "score": item.get("score", 0),
                        "match_level": item.get("match_level", ""),
                        "reasons": item.get("reasons", []),
                        "gaps": item.get("gaps", []),
                        "highlights": item.get("highlights", []),
                        "recommendation": item.get("recommendation", ""),
                        "resume_suggestions": item.get("resume_suggestions", ""),
                        "dimensions": item.get("dimensions", {}),
                    }
                    db.save_match_result(result_data)
                    count += 1
            
            log(f"  ✓ {match_file.name}: {len(results)} 条结果")
        except Exception as e:
            log(f"  ✗ {match_file.name} 失败: {e}")
    
    log(f"匹配结果迁移完成: {count} 条")
    return count


def run_migration():
    """执行完整迁移"""
    log("=" * 50)
    log("开始数据迁移")
    log("=" * 50)
    
    db = get_unified_db()
    
    # 迁移各类数据
    resume_count = migrate_resumes(db)
    history_count = migrate_job_history(db)
    job_count = migrate_jobs_jsonl(db)
    match_count = migrate_match_results(db)
    
    log("=" * 50)
    log("迁移完成统计:")
    log(f"  简历: {resume_count}")
    log(f"  历史记录: {history_count}")
    log(f"  JSONL 岗位: {job_count}")
    log(f"  匹配结果: {match_count}")
    log("=" * 50)
    
    # 打印数据库统计
    stats = db.get_stats()
    log("数据库统计:")
    log(f"  简历总数: {stats['resumes']['total']}")
    log(f"  岗位总数: {stats['jobs']['total']}")
    log(f"  匹配总数: {stats['matches']['total']}")
    log(f"  按平台: {stats['jobs']['by_platform']}")
    log("=" * 50)
    
    return stats


if __name__ == "__main__":
    run_migration()
