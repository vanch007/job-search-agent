"""
匹配相关 API 路由
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Form
from sqlalchemy import func

from src.api.dependencies import verify_credentials

router = APIRouter(prefix="/api", tags=["matches"])


@router.post("/match")
async def match_jobs(
    resume_id: str = Form(...),
    job_ids: Optional[str] = Form(None),
    only_relevant: bool = Form(True),  # 默认只匹配相关岗位
    username: str = Depends(verify_credentials)
):
    """执行岗位匹配（自动跳过已匹配过的岗位）
    
    Args:
        resume_id: 简历ID
        job_ids: 可选，指定要匹配的岗位ID列表（逗号分隔）
        only_relevant: 是否只匹配相关岗位（默认True，减少无效操作）
    """
    from src.resume import ResumeAnalyzer
    from src.resume.models import Job
    from src.matching import JobMatcher
    from src.database import get_unified_db
    
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    
    if not resume:
        raise HTTPException(status_code=404, detail="简历不存在")
    
    db = get_unified_db()
    
    # 只获取相关岗位进行匹配
    all_jobs_data = db.list_jobs(
        has_match=False,
        resume_id=resume_id,
        only_relevant=only_relevant,  # 传递 only_relevant 参数
        show_hidden=False,
        limit=2000
    )
    
    matched_count = len(db.get_matched_job_ids(resume_id))
    print(f"[匹配API] resume_id={resume_id}, 已匹配={matched_count}, 未匹配={len(all_jobs_data)}, only_relevant={only_relevant}")
    
    jobs = []
    for job_data in all_jobs_data:
        jobs.append(Job(
            id=job_data["id"],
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
        ))
    
    if not jobs:
        if matched_count > 0:
            return {"message": f"所有岗位都已匹配过（共 {matched_count} 个）", "results": []}
        raise HTTPException(status_code=404, detail="没有可匹配的岗位")
    
    if job_ids:
        target_ids = set(job_ids.split(","))
        jobs = [j for j in jobs if j.id in target_ids]
    
    skipped_count = matched_count
    print(f"[匹配API] 开始匹配 {len(jobs)} 个未匹配岗位")
    
    async def save_batch_results(batch_results, rid):
        """每批完成后立即保存到数据库"""
        for result in batch_results:
            db_result = {
                "resume_id": rid,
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
    
    matcher = JobMatcher()
    results = await matcher.match_and_rank(
        resume, 
        jobs,
        save_callback=save_batch_results,
        resume_id=resume_id
    )
    
    output_file = matcher.save_results(results, resume_id=resume_id)
    
    # ========== 新增：隐藏低分岗位（60分以下） ==========
    MIN_SCORE_TO_KEEP = 60
    hidden_count = 0
    suitable_jobs = []
    
    for result in results:
        if result.score < MIN_SCORE_TO_KEEP:
            # 隐藏低分岗位
            db.hide_job(result.job.id)
            hidden_count += 1
        else:
            suitable_jobs.append(result)
    
    if hidden_count > 0:
        print(f"[匹配API] 已隐藏 {hidden_count} 个低分岗位（<{MIN_SCORE_TO_KEEP}分）")
    
    # ========== 新增：生成按薪资分层的综合简历优化建议 ==========
    comprehensive_suggestion = ""
    if suitable_jobs:
        try:
            from src.llm import get_llm_pro
            llm = get_llm_pro()
            
            # 按薪资分层
            salary_tiers = {
                "high": [],     # 30k+
                "mid": [],      # 15k-30k
                "entry": []     # <15k
            }
            
            for r in suitable_jobs:
                salary_max = r.job.salary_max or 0
                if salary_max >= 30:
                    salary_tiers["high"].append(r)
                elif salary_max >= 15:
                    salary_tiers["mid"].append(r)
                else:
                    salary_tiers["entry"].append(r)
            
            # 构建提示词
            tier_summaries = []
            for tier_name, tier_results in [("高薪岗位(30k+)", salary_tiers["high"]), 
                                             ("中等薪资(15-30k)", salary_tiers["mid"]),
                                             ("入门级(<15k)", salary_tiers["entry"])]:
                if tier_results:
                    jobs_info = []
                    for r in tier_results[:5]:  # 每档最多5个
                        jobs_info.append(f"- {r.job.title}@{r.job.company} (匹配{r.score}分): 缺口:{','.join(r.gaps[:3]) if r.gaps else '无'}")
                    tier_summaries.append(f"【{tier_name}】({len(tier_results)}个)\n" + "\n".join(jobs_info))
            
            if tier_summaries:
                resume_summary = resume.profile.model_dump() if resume.profile else {"raw": resume.raw_text[:1000]}
                prompt = f"""作为专业猎头，分析候选人简历与各薪资档位岗位的匹配情况，给出分层优化建议。

## 候选人简历摘要
{resume_summary}

## 各薪资档位岗位匹配情况
{chr(10).join(tier_summaries)}

## 请提供：
1. **整体评估**：候选人的核心竞争力和主要短板
2. **各档位突破建议**：
   - 高薪岗位：需要补充/提升的关键能力
   - 中等薪资：当前最匹配的岗位类型和发展方向
   - 入门级：可作为跳板的机会和快速提升路径
3. **简历优化重点**：具体的简历修改建议（2-3条）

请用专业但通俗的语言，给出可操作的建议。"""
                
                comprehensive_suggestion = await llm.generate(prompt)
                print(f"[匹配API] 已生成综合简历优化建议（{len(comprehensive_suggestion)}字）")
                
                # 保存到数据库
                db.save_comprehensive_suggestion(resume_id, comprehensive_suggestion)
                print(f"[匹配API] 综合建议已保存到数据库")
                
        except Exception as e:
            print(f"[匹配API] 生成综合建议失败: {e}")
    
    return {
        "message": f"匹配完成，保留 {len(suitable_jobs)} 个适合岗位，隐藏 {hidden_count} 个低分岗位",
        "output_file": str(output_file),
        "skipped_count": skipped_count,
        "hidden_count": hidden_count,
        "suitable_count": len(suitable_jobs),
        "comprehensive_suggestion": comprehensive_suggestion,
        "results": [
            {
                "job_id": r.job.id,
                "title": r.job.title,
                "company": r.job.company,
                "score": r.score,
                "match_level": r.match_level
            }
            for r in suitable_jobs[:20]
        ]
    }


@router.get("/matches")
async def list_matches(username: str = Depends(verify_credentials)):
    """获取所有匹配结果"""
    from src.database import get_unified_db
    from src.database.models import MatchResultModel
    
    db = get_unified_db()
    
    with db.session_scope() as session:
        results = session.query(
            MatchResultModel.resume_id,
            func.count(MatchResultModel.id).label('total_jobs'),
            func.max(MatchResultModel.created_at).label('matched_at')
        ).group_by(MatchResultModel.resume_id).all()
        
        matches = []
        for resume_id, total_jobs, matched_at in results:
            matches.append({
                "filename": f"match_{resume_id}.json",
                "resume_id": resume_id,
                "matched_at": matched_at.isoformat() if matched_at else None,
                "total_jobs": total_jobs,
            })
    
    return matches


@router.get("/matches/{filename}")
async def get_match_detail(filename: str, username: str = Depends(verify_credentials)):
    """获取匹配结果详情（按推荐程度排序）"""
    from src.database import get_unified_db
    
    parts = filename.replace(".json", "").split("_")
    if len(parts) >= 2:
        resume_id = parts[1]
    else:
        raise HTTPException(status_code=400, detail="无效的文件名格式")
    
    db = get_unified_db()
    results = db.list_match_results(resume_id=resume_id, limit=200)
    
    if not results:
        raise HTTPException(status_code=404, detail="匹配结果不存在")
    
    # 按分数降序排序（推荐程度从高到低）
    sorted_results = sorted(results, key=lambda x: x.get("score", 0), reverse=True)
    
    # 获取保存的综合建议
    comprehensive_suggestion = db.get_comprehensive_suggestion(resume_id)
    
    return {
        "resume_id": resume_id,
        "matched_at": sorted_results[0].get("created_at") if sorted_results else None,
        "total_jobs": len(sorted_results),
        "comprehensive_suggestion": comprehensive_suggestion,
        "results": [
            {
                "job": r.get("job", {}),
                "score": r.get("score"),
                "match_level": r.get("match_level"),
                "reasons": r.get("reasons", []),
                "gaps": r.get("gaps", []),
                "highlights": r.get("highlights", []),
                "recommendation": r.get("recommendation"),
                "resume_suggestions": r.get("resume_suggestions"),
                "dimensions": r.get("dimensions", {}),
            }
            for r in sorted_results
        ]
    }


@router.post("/generate-resume-optimization")
async def generate_resume_optimization(
    resume_id: str = Form(...),
    min_score: int = Form(80),
    username: str = Depends(verify_credentials)
):
    """
    生成简历优化建议
    
    基于高分匹配岗位（默认80分以上）分析简历不足，生成针对性优化建议
    """
    from src.database import get_unified_db
    from src.llm import get_llm_pro
    from src.resume import ResumeAnalyzer
    
    db = get_unified_db()
    
    # 获取简历
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="简历不存在")
    
    # 获取高分匹配结果
    results = db.list_match_results(resume_id=resume_id, limit=200)
    high_score_results = [r for r in results if r.get("score", 0) >= min_score]
    
    if not high_score_results:
        raise HTTPException(status_code=400, detail=f"没有 {min_score} 分以上的匹配结果，请先进行岗位匹配")
    
    # 提取关键信息
    jobs_analysis = []
    all_gaps = []
    all_highlights = []
    
    for r in high_score_results[:10]:  # 最多分析10个高分岗位
        job = r.get("job", {})
        jobs_analysis.append({
            "title": job.get("title"),
            "company": job.get("company"),
            "salary": job.get("salary"),
            "score": r.get("score"),
            "gaps": r.get("gaps", []),
            "highlights": r.get("highlights", [])
        })
        all_gaps.extend(r.get("gaps", []))
        all_highlights.extend(r.get("highlights", []))
    
    # 统计高频差距
    from collections import Counter
    gap_counter = Counter(all_gaps)
    top_gaps = gap_counter.most_common(10)
    
    highlight_counter = Counter(all_highlights)
    top_highlights = highlight_counter.most_common(10)
    
    # 构建 LLM 提示词
    resume_summary = resume.profile.model_dump() if resume.profile else {"raw": resume.raw_text[:1500]}
    
    prompt = f"""作为资深 HR 和职业规划专家，请基于以下信息，为求职者生成一份**详细的简历优化方案**。

## 一、求职者简历摘要
{resume_summary}

## 二、高匹配岗位分析（{len(high_score_results)} 个 {min_score}+ 分岗位）

### 岗位列表
{chr(10).join([f"- {j['title']}@{j['company']} ({j['score']}分) - 薪资:{j['salary']}" for j in jobs_analysis])}

### 高频优势（简历亮点）
{chr(10).join([f"- {h[0]}（出现{h[1]}次）" for h in top_highlights[:5]])}

### 高频差距（需要弥补）
{chr(10).join([f"- {g[0]}（出现{g[1]}次）" for g in top_gaps[:5]])}

## 三、请生成简历优化方案

### 1. 核心定位建议
- 目标岗位定位
- 核心竞争力提炼

### 2. 简历内容优化

#### 2.1 工作经历优化
- 如何突出与目标岗位相关的项目经验
- 量化成果的具体建议（数字、百分比、金额等）

#### 2.2 技能描述优化
- 需要补充展示的技能
- 技能表述方式优化

#### 2.3 自我评价/个人总结优化
- 针对目标岗位的个人品牌定位
- 建议的自我评价文案（100字左右）

### 3. 差距弥补计划
针对高频差距，给出可操作的提升建议：
- 短期可补充的内容（2周内）
- 中期需要积累的经验（1-3个月）

### 4. 简历格式建议
- 排版和结构建议
- 关键词优化建议

请用专业、具体、可操作的语言撰写，避免空泛建议。"""

    try:
        llm = get_llm_pro()
        optimization_result = await llm.generate(prompt)
        
        # 保存到数据库
        db.save_comprehensive_suggestion(resume_id, optimization_result)
        
        return {
            "success": True,
            "resume_id": resume_id,
            "analyzed_jobs": len(high_score_results),
            "min_score": min_score,
            "top_gaps": [g[0] for g in top_gaps[:5]],
            "top_highlights": [h[0] for h in top_highlights[:5]],
            "optimization": optimization_result
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成优化建议失败: {str(e)}")


@router.post("/interview-tips")
async def generate_interview_tips(
    resume_id: str = Form(...),
    job_id: str = Form(...),
    username: str = Depends(verify_credentials)
):
    """
    生成面试准备建议
    
    根据简历和目标岗位，生成个性化的面试准备建议，包括：
    - 可能的技术面试问题和参考答案
    - 行为面试问题和STAR回答框架
    - 候选人优势包装建议
    - 短板应对策略
    - 面试准备清单
    """
    from src.database import get_unified_db
    from src.resume import ResumeAnalyzer
    from src.resume.models import Job
    from src.interview import InterviewCoach
    
    db = get_unified_db()
    
    # 获取简历
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="简历不存在")
    
    # 获取岗位
    job_data = db.get_job(job_id)
    if not job_data:
        raise HTTPException(status_code=404, detail="岗位不存在")
    
    # 构建Job对象
    job = Job(
        id=job_data["id"],
        platform=job_data.get("platform"),
        title=job_data.get("title"),
        company=job_data.get("company"),
        location=job_data.get("location"),
        salary=job_data.get("salary"),
        experience=job_data.get("experience"),
        education=job_data.get("education"),
        description=job_data.get("description"),
        requirements=job_data.get("requirements", []),
        url=job_data.get("url"),
    )
    
    # 生成面试建议
    try:
        coach = InterviewCoach()
        result = await coach.generate_interview_tips(resume, job, save_result=True)
        
        return {
            "success": True,
            "resume_id": resume_id,
            "job_id": job_id,
            "job_title": job.title,
            "company": job.company,
            "tips": result.get("tips", {}),
            "generated_at": result.get("generated_at")
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成面试建议失败: {str(e)}")


@router.get("/interview-tips/{resume_id}/{job_id}")
async def get_interview_tips(
    resume_id: str,
    job_id: str,
    username: str = Depends(verify_credentials)
):
    """获取已保存的面试建议"""
    from src.database import get_unified_db
    
    db = get_unified_db()
    tips = db.get_interview_tips(resume_id, job_id)
    
    if not tips:
        raise HTTPException(status_code=404, detail="面试建议不存在，请先生成")
    
    return tips


@router.get("/interview-tips/{resume_id}")
async def list_interview_tips(
    resume_id: str,
    username: str = Depends(verify_credentials)
):
    """获取某份简历的所有面试建议"""
    from src.database import get_unified_db
    
    db = get_unified_db()
    tips_list = db.list_interview_tips(resume_id)
    
    return {
        "resume_id": resume_id,
        "total": len(tips_list),
        "tips": tips_list
    }


@router.post("/interview-tips/quick")
async def generate_quick_interview_tips(
    resume_id: str = Form(...),
    job_id: str = Form(...),
    username: str = Depends(verify_credentials)
):
    """
    生成快速面试提示（简化版，响应更快）
    
    返回：
    - 3个最可能被问到的问题
    - 3个核心优势
    - 3个需要重点准备的方面
    """
    from src.database import get_unified_db
    from src.resume import ResumeAnalyzer
    from src.resume.models import Job
    from src.interview import InterviewCoach
    
    db = get_unified_db()
    
    # 获取简历
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="简历不存在")
    
    # 获取岗位
    job_data = db.get_job(job_id)
    if not job_data:
        raise HTTPException(status_code=404, detail="岗位不存在")
    
    job = Job(
        id=job_data["id"],
        platform=job_data.get("platform"),
        title=job_data.get("title"),
        company=job_data.get("company"),
        description=job_data.get("description"),
        requirements=job_data.get("requirements", []),
    )
    
    try:
        coach = InterviewCoach()
        result = await coach.generate_quick_tips(resume, job)
        
        return {
            "success": True,
            "resume_id": resume_id,
            "job_id": job_id,
            "tips": result
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成面试提示失败: {str(e)}")


@router.get("/skill-analysis/{resume_id}")
async def get_skill_analysis(
    resume_id: str,
    username: str = Depends(verify_credentials)
):
    """
    获取技能差距分析
    
    分析简历技能与高分匹配岗位的差距
    """
    from src.database import get_unified_db
    from src.resume import ResumeAnalyzer
    from src.matching.skill_analysis import SkillAnalyzer
    
    db = get_unified_db()
    
    # 获取简历
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="简历不存在")
    
    # 获取高分匹配岗位
    match_results = db.list_match_results(resume_id=resume_id, min_score=60, limit=50)
    
    if not match_results:
        raise HTTPException(status_code=400, detail="没有匹配结果，请先进行岗位匹配")
    
    # 提取岗位数据
    jobs = [r.get("job", {}) for r in match_results if r.get("job")]
    
    # 分析技能差距
    skill_analyzer = SkillAnalyzer()
    analysis = skill_analyzer.analyze_skill_gap(resume, jobs)
    
    return {
        "success": True,
        "resume_id": resume_id,
        "analysis": analysis
    }


@router.post("/skill-recommendations")
async def generate_skill_recommendations(
    resume_id: str = Form(...),
    username: str = Depends(verify_credentials)
):
    """
    生成技能提升建议
    
    使用 LLM 分析技能差距并生成个性化提升建议
    """
    from src.database import get_unified_db
    from src.resume import ResumeAnalyzer
    from src.matching.skill_analysis import SkillAnalyzer
    
    db = get_unified_db()
    
    # 获取简历
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="简历不存在")
    
    # 获取高分匹配岗位
    match_results = db.list_match_results(resume_id=resume_id, min_score=70, limit=30)
    
    if not match_results:
        raise HTTPException(status_code=400, detail="没有高分匹配结果，请先进行岗位匹配")
    
    # 提取岗位数据
    jobs = [r.get("job", {}) for r in match_results if r.get("job")]
    
    # 生成建议
    try:
        skill_analyzer = SkillAnalyzer()
        recommendations = await skill_analyzer.generate_skill_recommendations(resume, jobs)
        
        return {
            "success": True,
            "resume_id": resume_id,
            "recommendations": recommendations
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成建议失败: {str(e)}")
