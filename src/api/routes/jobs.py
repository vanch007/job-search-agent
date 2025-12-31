"""
岗位管理相关 API 路由
"""

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from src.api.dependencies import verify_credentials
from src.api.models import SearchRequest, BatchHideRequest

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("")
async def list_jobs(
    platform: Optional[str] = None,
    keyword: Optional[str] = None,
    location: Optional[str] = None,
    has_match: Optional[bool] = None,
    has_description: Optional[bool] = None,  # 新增：是否有详情
    only_relevant: Optional[bool] = True,  # 默认只显示相关岗位
    sort_by: Optional[str] = None,
    username: str = Depends(verify_credentials)
):
    """
    获取采集的岗位列表（包含匹配分数）
    
    Args:
        platform: 平台筛选
        keyword: 关键词搜索
        location: 工作地点筛选
        has_match: True=只显示已匹配, False=只显示未匹配
        has_description: True=只显示有详情, False=只显示无详情
        only_relevant: True=只显示相关岗位, False=显示所有岗位
        sort_by: 排序方式 (score/date/company)
    """
    from src.database import get_unified_db
    
    db = get_unified_db()
    
    jobs_data = db.list_jobs(
        platform=platform,
        keyword=keyword,
        location=location,
        has_match=has_match,
        has_description=has_description,
        only_relevant=only_relevant,
        sort_by=sort_by,
        show_hidden=False,
        limit=500
    )
    
    return jobs_data


# 注意：固定路径路由必须放在动态路由 /{job_id} 之前

@router.delete("/clear")
async def clear_all_jobs(
    platform: Optional[str] = None,
    username: str = Depends(verify_credentials)
):
    """清空岗位数据"""
    from src.database import get_unified_db
    
    db = get_unified_db()
    count = db.clear_jobs(platform=platform)
    
    return {"message": f"已清空 {count} 个岗位", "deleted_count": count}


@router.delete("/history")
async def clear_job_history(
    username: str = Depends(verify_credentials)
):
    """清空岗位采集历史记录"""
    from src.scrapers.job_history import get_history_manager
    
    history = get_history_manager()
    history.clear()
    
    return {"message": "采集历史已清空"}


@router.delete("/{job_id}")
async def delete_job(
    job_id: str,
    username: str = Depends(verify_credentials)
):
    """隐藏单个岗位（软删除，保留用于跳过重复采集）"""
    from src.database import get_unified_db
    
    db = get_unified_db()
    success = db.hide_job(job_id)
    
    if success:
        return {"message": "岗位已隐藏", "job_id": job_id}
    else:
        raise HTTPException(status_code=404, detail="岗位不存在")


@router.post("/{job_id}/refresh")
async def refresh_job_detail(
    job_id: str,
    username: str = Depends(verify_credentials)
):
    """重新采集岗位详情"""
    from src.database import get_unified_db
    from src.scrapers import get_scraper
    from src.resume import ResumeAnalyzer
    from src.scrapers.quick_scorer import QuickScorer
    
    db = get_unified_db()
    job_data = db.get_job(job_id)
    
    if not job_data:
        raise HTTPException(status_code=404, detail="岗位不存在")
        
    if not job_data.get("url"):
        raise HTTPException(status_code=400, detail="岗位没有 URL，无法刷新")
        
    platform = job_data.get("platform")
    if not platform:
        # 尝试从 ID 推断
        if "boss" in job_id: platform = "boss"
        elif "liepin" in job_id: platform = "liepin"
        elif "zhaopin" in job_id: platform = "zhaopin"
        else:
            raise HTTPException(status_code=400, detail="无法识别平台")
            
    # 获取详情
    try:
        scraper = get_scraper(platform)
        async with scraper:
            await scraper.start(headless=True)
            detail_job = await scraper.get_job_detail(job_data["url"])
            
            if detail_job and detail_job.description:
                # 更新数据库
                job_data["description"] = detail_job.description
                job_data["requirements"] = detail_job.requirements
                job_data["benefits"] = detail_job.benefits
                if detail_job.salary: job_data["salary"] = detail_job.salary
                
                # 重新评分 (如果有最新简历)
                # analyzer = ResumeAnalyzer()
                # 暂时跳过评分，因为没有 resume_id 上下文
                
                db.save_job(job_data)
                return {"message": "详情更新成功", "job": job_data}
            else:
                return {"message": "未采集到详情内容", "job": job_data}
                
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"刷新失败: {str(e)}")


@router.post("/fetch-details-batch")
async def fetch_details_batch(
    request: BatchHideRequest,  # 复用 BatchHideRequest，只需要 job_ids
    username: str = Depends(verify_credentials)
):
    """批量采集岗位详情"""
    from src.database import get_unified_db
    from src.scrapers import get_scraper
    
    db = get_unified_db()
    results = {"success": 0, "failed": 0, "errors": []}
    
    # 按平台分组
    jobs_by_platform = {}
    for job_id in request.job_ids:
        job_data = db.get_job(job_id)
        if job_data:
            platform = job_data.get("platform", "")
            if platform not in jobs_by_platform:
                jobs_by_platform[platform] = []
            jobs_by_platform[platform].append(job_data)
    
    # 按平台采集
    for platform, jobs in jobs_by_platform.items():
        try:
            scraper = get_scraper(platform)
            async with scraper:
                for job_data in jobs:
                    try:
                        if not job_data.get("url"):
                            continue
                        
                        detail_job = await scraper.get_job_detail(job_data["url"])
                        
                        if detail_job and detail_job.description:
                            job_data["description"] = detail_job.description
                            if detail_job.requirements:
                                job_data["requirements"] = detail_job.requirements
                            if detail_job.benefits:
                                job_data["benefits"] = detail_job.benefits
                            db.save_job(job_data)
                            results["success"] += 1
                        else:
                            results["failed"] += 1
                            
                        # 避免请求过快
                        import asyncio
                        await asyncio.sleep(1)
                        
                    except Exception as e:
                        results["failed"] += 1
                        results["errors"].append(f"{job_data.get('title', 'Unknown')}: {str(e)}")
        except Exception as e:
            results["errors"].append(f"Platform {platform}: {str(e)}")
    
    return {
        "message": f"采集完成: 成功 {results['success']} 个, 失败 {results['failed']} 个",
        "results": results
    }


@router.post("/hide-batch")
async def hide_jobs_batch(
    request: BatchHideRequest,
    username: str = Depends(verify_credentials)
):
    """批量隐藏岗位"""
    from src.database import get_unified_db
    
    db = get_unified_db()
    count = db.hide_jobs_batch(request.job_ids)
    
    return {"message": f"已隐藏 {count} 个岗位", "hidden_count": count}


@router.post("/dedupe")
async def dedupe_jobs(
    only_relevant: Optional[bool] = True,  # 默认只处理相关岗位
    username: str = Depends(verify_credentials)
):
    """
    LLM 智能去重：分析同一公司的多个岗位，识别并标记重复岗位
    只对有2个及以上岗位的公司进行处理
    使用 SSE 流式返回进度
    
    Args:
        only_relevant: 是否只处理相关岗位（默认True，减少无效操作）
    """
    from src.database import get_unified_db
    from src.llm import get_llm_flash
    import uuid
    
    db = get_unified_db()
    llm = get_llm_flash()  # 使用 Flash 模型节省成本
    
    # 并发控制：最多同时处理5个公司
    PARALLEL_LIMIT = 5
    
    async def generate_progress():
        try:
            # 传递 only_relevant 参数
            companies = db.get_companies_with_multi_jobs(only_relevant=only_relevant)
            total_companies = len(companies)
            
            yield f"data: {json.dumps({'type': 'start', 'total': total_companies, 'only_relevant': only_relevant, 'parallel': PARALLEL_LIMIT})}\n\n"
            
            total_duplicates = 0
            processed_count = 0
            results_queue = []
            
            # 并行处理单个公司的函数
            async def process_company(company_info, semaphore):
                nonlocal total_duplicates, processed_count
                async with semaphore:
                    company = company_info["company"]
                    job_count = company_info["job_count"]
                    
                    # 传递 only_relevant 参数
                    jobs = db.get_jobs_by_company(company, only_relevant=only_relevant)
                    
                    result_data = {
                        "company": company,
                        "job_count": job_count,
                        "groups": 0,
                        "duplicates": 0,
                        "error": None
                    }
                    
                    if len(jobs) >= 2:
                        try:
                            result = await llm.dedupe_jobs(company, jobs)
                            
                            groups = result.get("groups", [])
                            if groups:
                                group_id = str(uuid.uuid4())[:8]
                                db_groups = []
                                
                                for g in groups:
                                    db_groups.append({
                                        "representative_id": g["representative_id"],
                                        "duplicate_ids": g["duplicate_ids"],
                                        "group_id": f"{group_id}_{g['representative_id'][:8]}"
                                    })
                                    total_duplicates += len(g["duplicate_ids"])
                                
                                db.update_job_groups(db_groups)
                                
                                result_data["groups"] = len(groups)
                                result_data["duplicates"] = sum(len(g['duplicate_ids']) for g in groups)
                        except Exception as e:
                            result_data["error"] = str(e)
                    
                    processed_count += 1
                    return result_data
            
            # 使用信号量限制并发
            semaphore = asyncio.Semaphore(PARALLEL_LIMIT)
            
            # 分批并行处理
            batch_size = PARALLEL_LIMIT * 2  # 每批10个
            for batch_start in range(0, len(companies), batch_size):
                batch = companies[batch_start:batch_start + batch_size]
                
                # 并行处理这一批
                tasks = [process_company(c, semaphore) for c in batch]
                batch_results = await asyncio.gather(*tasks, return_exceptions=True)
                
                # 发送这一批的结果
                for result in batch_results:
                    if isinstance(result, Exception):
                        yield f"data: {json.dumps({'type': 'error', 'error': str(result)})}\n\n"
                    else:
                        if result["error"]:
                            yield f"data: {json.dumps({'type': 'error', 'company': result['company'], 'error': result['error']})}\n\n"
                        elif result["groups"] > 0:
                            yield f"data: {json.dumps({'type': 'found', 'company': result['company'], 'groups': result['groups'], 'duplicates': result['duplicates']})}\n\n"
                
                # 发送进度（使用 current 与前端匹配）
                yield f"data: {json.dumps({'type': 'progress', 'current': processed_count, 'total': total_companies, 'company': batch[-1]['company'] if batch else ''})}\n\n"
            
            yield f"data: {json.dumps({'type': 'complete', 'total_duplicates': total_duplicates, 'processed': processed_count, 'message': f'去重完成！共处理 {processed_count} 家公司，发现 {total_duplicates} 个重复岗位'})}\n\n"
            
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"
    
    return StreamingResponse(
        generate_progress(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        }
    )


@router.get("/stats")
async def get_job_stats(
    username: str = Depends(verify_credentials)
):
    """获取岗位统计信息"""
    from src.database import get_unified_db
    
    db = get_unified_db()
    stats = db.get_stats()
    
    return {
        "total_jobs": stats["jobs"]["total"],
        "by_platform": stats["jobs"]["by_platform"],
        "history": {
            "total": stats["jobs"]["total"],
            "relevant": stats["jobs"]["by_status"].get("relevant", 0),
            "irrelevant": stats["jobs"]["by_status"].get("irrelevant", 0),
        }
    }


@router.post("/generate-keywords")
async def generate_keywords(
    resume_id: str,
    use_llm: bool = False,
    max_keywords: int = 5,
    username: str = Depends(verify_credentials)
):
    """
    根据简历智能生成搜索关键词
    
    Args:
        resume_id: 简历ID或名称
        use_llm: 是否使用LLM增强生成
        max_keywords: 最大关键词数量
    
    Returns:
        {
            "keywords": ["搜索词1", "搜索词2", ...],
            "details": [{"query": "...", "type": "...", "priority": 1, "description": "..."}]
        }
    """
    from src.resume import ResumeAnalyzer
    from src.llm.search_generator import SearchQueryGenerator
    
    # 加载简历
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    
    if not resume or not resume.profile:
        raise HTTPException(status_code=404, detail=f"简历 {resume_id} 不存在或未解析")
    
    # 生成搜索词
    generator = SearchQueryGenerator()
    
    if use_llm:
        queries = await generator.generate_queries_with_llm(resume.profile, max_keywords)
    else:
        queries = generator.generate_queries_from_resume(resume.profile, max_keywords)
    
    keywords = [q["query"] for q in queries]
    
    return {
        "resume_id": resume_id,
        "resume_name": resume.filename,
        "keywords": keywords,
        "details": queries
    }


@router.post("/search")
async def search_jobs(
    search_req: SearchRequest,
    username: str = Depends(verify_credentials)
):
    """手动搜索岗位（支持简历感知的智能过滤 + 多平台并行采集）"""
    from src.scrapers import get_scraper
    from src.utils import log_time
    
    # 加载简历（如果指定了 resume_id）
    resume_profile = None
    if search_req.resume_id:
        from src.resume import ResumeAnalyzer
        analyzer = ResumeAnalyzer()
        resume = await analyzer.load_resume(search_req.resume_id)
        if resume and resume.profile:
            resume_profile = resume.profile
            log_time(f"[简历感知] 已加载简历: {resume.filename}, 期望薪资: {resume_profile.expected_salary}")
        else:
            log_time(f"[简历感知] 未找到简历 {search_req.resume_id}，使用普通采集")
    
    log_time(f"[并行采集] 启动 {len(search_req.platforms)} 个平台并行采集...")
    
    async def search_single_platform(platform: str):
        """单平台采集任务"""
        platform_jobs = []
        try:
            scraper = get_scraper(platform)
            async with scraper:
                for keyword in search_req.keywords:
                    log_time(f"[{platform}] 开始搜索: {keyword}")
                    jobs = await scraper.search_jobs(
                        keyword=keyword,
                        location=search_req.location,
                        max_pages=search_req.max_pages,
                        enable_filter=search_req.enable_filter,
                        filter_threshold=search_req.filter_threshold,
                        fetch_details=search_req.fetch_details,
                        resume=resume_profile,  # 传递简历信息
                    )
                    platform_jobs.extend(jobs)
                    log_time(f"[{platform}] {keyword} 完成，获取 {len(jobs)} 个岗位")
        except Exception as e:
            log_time(f"[{platform}] 搜索出错: {e}")
        return platform_jobs
    
    results = await asyncio.gather(
        *[search_single_platform(p) for p in search_req.platforms],
        return_exceptions=True
    )
    
    all_jobs = []
    for i, result in enumerate(results):
        platform = search_req.platforms[i]
        if isinstance(result, Exception):
            log_time(f"[{platform}] 采集失败: {result}")
        elif result:
            all_jobs.extend([j.to_dict() for j in result])
            log_time(f"[{platform}] 贡献 {len(result)} 个岗位")
    
    resume_info = f"（简历感知模式）" if resume_profile else ""
    log_time(f"[并行采集] 全部完成{resume_info}，共 {len(all_jobs)} 个高质量岗位")
    
    return {
        "message": f"搜索完成，共找到 {len(all_jobs)} 个高质量岗位",
        "jobs": all_jobs,
        "resume_aware": resume_profile is not None
    }

