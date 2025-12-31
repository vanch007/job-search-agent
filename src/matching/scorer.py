"""
岗位匹配评分器
"""

import asyncio
from datetime import datetime
from typing import List, Optional
from pathlib import Path

from src.resume.models import Resume, ResumeProfile, Job, MatchResult
from src.utils import log_time


class JobMatcher:
    """岗位匹配器"""
    
    def __init__(self, llm=None):
        """
        初始化匹配器
        
        Args:
            llm: LLM 实例，如果不提供则使用默认配置
        """
        self.llm = llm
    
    def _get_llm(self):
        """获取 LLM 实例"""
        if self.llm is None:
            from src.llm import get_llm
            self.llm = get_llm()
        return self.llm
    
    async def match_single(self, resume: Resume, job: Job) -> MatchResult:
        """
        匹配单个岗位
        
        Args:
            resume: 简历对象
            job: 岗位对象
        
        Returns:
            匹配结果
        """
        llm = self._get_llm()
        
        # 准备简历数据
        resume_data = resume.profile.model_dump() if resume.profile else {"raw_text": resume.raw_text}
        job_data = job.to_dict()
        
        log_time(f"分析匹配: {job.title} @ {job.company}")
        
        # 调用 LLM 进行匹配分析
        match_result = await llm.match_job(resume_data, job_data)
        
        # 获取简历优化建议
        suggestions = await llm.suggest_optimization(resume_data, job_data)
        
        # 构建结果
        return MatchResult(
            job=job,
            score=match_result.get("score", 0),
            match_level=match_result.get("match_level", "未知"),
            reasons=match_result.get("reasons", []),
            gaps=match_result.get("gaps", []),
            highlights=match_result.get("highlights", []),
            recommendation=match_result.get("recommendation", ""),
            resume_suggestions=suggestions,
            dimensions=match_result.get("dimensions", {}),
            created_at=datetime.now()
        )
    
    async def match_batch(
        self,
        resume: Resume,
        jobs: List[Job],
        concurrency: int = 3,  # 并行批次数
        batch_size: int = 5,
        include_suggestions: bool = False,
        progress_callback=None,
        save_callback=None,
        resume_id: str = None
    ) -> List[MatchResult]:
        """
        批量匹配岗位（并行优化版：多批同时处理）
        
        Args:
            resume: 简历对象
            jobs: 岗位列表
            concurrency: 并行批次数（同时处理多少个批次）
            batch_size: 每批处理的岗位数量（每次LLM调用处理的岗位数）
            include_suggestions: 是否包含简历优化建议（耗时较长，默认关闭）
            progress_callback: 进度回调函数 (current, total, result)
            save_callback: 保存回调函数 (results, resume_id) - 每批完成后调用
            resume_id: 简历ID（用于保存回调）
        
        Returns:
            匹配结果列表（按分数排序）
        """
        total = len(jobs)
        
        if total == 0:
            return []
        
        log_time(f"开始并行批量匹配 {total} 个岗位（每批 {batch_size} 个，并行 {concurrency} 批）...")
        
        llm = self._get_llm()
        
        # 准备简历数据
        resume_data = resume.profile.model_dump() if resume.profile else {"raw_text": resume.raw_text}
        
        # 创建 job_id 到 Job 对象的映射
        job_map = {job.id: job for job in jobs}
        
        all_results = []
        processed_count = 0
        
        # 并发控制信号量
        semaphore = asyncio.Semaphore(concurrency)
        
        async def process_one_batch(batch_jobs, batch_num):
            """处理单个批次"""
            nonlocal processed_count
            
            async with semaphore:
                batch_jobs_data = [job.to_dict() for job in batch_jobs]
                
                log_time(f"[批次 {batch_num}] 处理 {len(batch_jobs)} 个岗位...")
                
                try:
                    # 调用LLM批量匹配
                    batch_results = await llm.match_jobs_batch(
                        resume_data, 
                        batch_jobs_data, 
                        batch_size=len(batch_jobs)
                    )
                    
                    # 转换结果
                    batch_match_results = []
                    for i, match_result in enumerate(batch_results):
                        job_id = match_result.get("job_id")
                        job = job_map.get(job_id)
                        
                        if not job and i < len(batch_jobs):
                            job = batch_jobs[i]
                        
                        if not job:
                            continue
                        
                        # 获取简历优化建议（可选）
                        suggestions = ""
                        if include_suggestions:
                            try:
                                suggestions = await llm.suggest_optimization(resume_data, job.to_dict())
                            except Exception as e:
                                log_time(f"获取优化建议失败 [{job.title}]: {e}")
                        
                        result = MatchResult(
                            job=job,
                            score=match_result.get("score", 0),
                            match_level=match_result.get("match_level", "未知"),
                            reasons=match_result.get("reasons", []),
                            gaps=match_result.get("gaps", []),
                            highlights=match_result.get("highlights", []),
                            recommendation=match_result.get("recommendation", ""),
                            resume_suggestions=suggestions,
                            dimensions=match_result.get("dimensions", {}),
                            created_at=datetime.now()
                        )
                        batch_match_results.append(result)
                        processed_count += 1
                        
                        # 进度回调
                        if progress_callback:
                            try:
                                await progress_callback(processed_count, total, result)
                            except Exception:
                                pass
                    
                    # 每批完成后立即保存到数据库
                    if save_callback and batch_match_results and resume_id:
                        try:
                            await save_callback(batch_match_results, resume_id)
                            log_time(f"[批次 {batch_num}] 已保存 {len(batch_match_results)} 个结果到数据库")
                        except Exception as e:
                            log_time(f"[批次 {batch_num}] 保存失败: {e}")
                    
                    log_time(f"[批次 {batch_num}] 完成，获取 {len(batch_match_results)} 个结果")
                    
                    return batch_match_results
                    
                except Exception as e:
                    log_time(f"[批次 {batch_num}] 匹配失败: {e}")
                    return []
        
        # 创建所有批次的任务
        batch_tasks = []
        for batch_start in range(0, total, batch_size):
            batch_jobs = jobs[batch_start:batch_start + batch_size]
            batch_num = batch_start // batch_size + 1
            batch_tasks.append(process_one_batch(batch_jobs, batch_num))
        
        # 并行执行所有批次
        batch_results_list = await asyncio.gather(*batch_tasks, return_exceptions=True)
        
        # 收集所有结果
        for batch_results in batch_results_list:
            if isinstance(batch_results, Exception):
                log_time(f"批次处理异常: {batch_results}")
            elif batch_results:
                all_results.extend(batch_results)
        
        # 按分数排序
        all_results.sort(key=lambda x: x.score, reverse=True)
        
        log_time(f"匹配完成，有效结果 {len(all_results)}/{total}")
        
        return all_results
    
    async def match_and_rank(
        self,
        resume: Resume,
        jobs: List[Job],
        min_score: int = 0,
        batch_size: int = 5,
        include_suggestions: bool = False,
        save_callback=None,
        resume_id: str = None
    ) -> List[MatchResult]:
        """
        匹配并筛选排名
        
        Args:
            resume: 简历对象
            jobs: 岗位列表
            min_score: 最低分数筛选（默认0，返回所有结果）
            batch_size: 每批处理的岗位数量
            include_suggestions: 是否包含简历优化建议
            save_callback: 保存回调函数 (results, resume_id) - 每批完成后调用
            resume_id: 简历ID（用于保存回调）
        
        Returns:
            筛选后的匹配结果列表
        """
        results = await self.match_batch(
            resume, 
            jobs, 
            batch_size=batch_size,
            include_suggestions=include_suggestions,
            save_callback=save_callback,
            resume_id=resume_id
        )
        
        # 筛选分数达标的结果
        if min_score > 0:
            filtered = [r for r in results if r.score >= min_score]
            log_time(f"筛选后剩余 {len(filtered)} 个岗位（分数 >= {min_score}）")
            return filtered
        
        return results
    
    def save_results(
        self,
        results: List[MatchResult],
        output_dir: Optional[Path] = None,
        resume_id: str = None
    ):
        """
        保存匹配结果（同时保存到文件和数据库）
        
        Args:
            results: 匹配结果列表
            output_dir: 输出目录
            resume_id: 简历 ID
        """
        import json
        from src.config import MATCHES_DIR
        from src.database import get_unified_db
        
        output_dir = output_dir or MATCHES_DIR
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # 生成文件名
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"match_{resume_id or 'unknown'}_{timestamp}.json"
        output_file = output_dir / filename
        
        # 转换为可序列化的格式
        data = {
            "resume_id": resume_id,
            "matched_at": datetime.now().isoformat(),
            "total_jobs": len(results),
            "results": []
        }
        
        # 保存到数据库
        db = get_unified_db()
        
        for result in results:
            result_dict = {
                "job": result.job.to_dict(),
                "score": result.score,
                "match_level": result.match_level,
                "reasons": result.reasons,
                "gaps": result.gaps,
                "highlights": result.highlights,
                "recommendation": result.recommendation,
                "resume_suggestions": result.resume_suggestions,
                "dimensions": result.dimensions,
            }
            data["results"].append(result_dict)
            
            # 保存到数据库
            if resume_id and result.job.id:
                db_result = {
                    "resume_id": resume_id,
                    "job_id": result.job.id,
                    "score": result.score,
                    "match_level": result.match_level,
                    "reasons": result.reasons,
                    "gaps": result.gaps,
                    "highlights": result.highlights,
                    "recommendation": result.recommendation,
                    "resume_suggestions": result.resume_suggestions,
                    "dimensions": result.dimensions,
                }
                db.save_match_result(db_result)
        
        # 保存到文件（备份）
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        
        log_time(f"匹配结果已保存: {output_file} 及数据库")
        
        return output_file
    
    def load_results(self, file_path: Path) -> List[MatchResult]:
        """
        加载匹配结果
        
        Args:
            file_path: 结果文件路径
        
        Returns:
            匹配结果列表
        """
        import json
        
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        results = []
        for item in data.get("results", []):
            job = Job(**item["job"])
            result = MatchResult(
                job=job,
                score=item["score"],
                match_level=item["match_level"],
                reasons=item.get("reasons", []),
                gaps=item.get("gaps", []),
                highlights=item.get("highlights", []),
                recommendation=item.get("recommendation", ""),
                resume_suggestions=item.get("resume_suggestions", ""),
                dimensions=item.get("dimensions", {}),
            )
            results.append(result)
        
        return results
    
    def generate_report(self, results: List[MatchResult]) -> str:
        """
        生成匹配报告
        
        Args:
            results: 匹配结果列表
        
        Returns:
            Markdown 格式报告
        """
        report = []
        report.append("# 岗位匹配报告\n")
        report.append(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        report.append(f"匹配岗位数: {len(results)}\n\n")
        
        # 统计
        high_match = len([r for r in results if r.score >= 80])
        mid_match = len([r for r in results if 60 <= r.score < 80])
        low_match = len([r for r in results if r.score < 60])
        
        report.append("## 匹配统计\n")
        report.append(f"- 🟢 高度匹配 (≥80分): {high_match} 个\n")
        report.append(f"- 🟡 中度匹配 (60-79分): {mid_match} 个\n")
        report.append(f"- 🔴 低度匹配 (<60分): {low_match} 个\n\n")
        
        # 推荐岗位
        report.append("## 推荐岗位\n\n")
        
        for i, result in enumerate(results[:10], 1):
            emoji = "🟢" if result.score >= 80 else ("🟡" if result.score >= 60 else "🔴")
            report.append(f"### {i}. {result.job.title} @ {result.job.company}\n\n")
            report.append(f"- 匹配度: {emoji} {result.score}分 ({result.match_level})\n")
            report.append(f"- 薪资: {result.job.salary or '面议'}\n")
            report.append(f"- 地点: {result.job.location or '未知'}\n")
            report.append(f"- 平台: {result.job.platform}\n")
            report.append(f"- 链接: {result.job.url}\n\n")
            
            if result.highlights:
                report.append("**亮点:**\n")
                for h in result.highlights[:3]:
                    report.append(f"- {h}\n")
                report.append("\n")
            
            if result.gaps:
                report.append("**不足:**\n")
                for g in result.gaps[:3]:
                    report.append(f"- {g}\n")
                report.append("\n")
            
            if result.resume_suggestions:
                report.append("**简历建议:**\n")
                # 截取前500字
                suggestions = result.resume_suggestions[:500]
                if len(result.resume_suggestions) > 500:
                    suggestions += "..."
                report.append(f"{suggestions}\n\n")
            
            report.append("---\n\n")
        
        return "".join(report)
