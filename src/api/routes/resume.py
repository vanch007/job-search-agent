"""
简历管理相关 API 路由
"""

import json
import uuid
from datetime import datetime
from pathlib import Path

import aiofiles
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Request

from src.api.dependencies import verify_credentials
from src.api.models import ResumeInput
from src.config import RESUMES_DIR

router = APIRouter(prefix="/api/resume", tags=["resume"])


@router.post("/upload")
async def upload_resume(
    file: UploadFile = File(...),
    username: str = Depends(verify_credentials)
):
    """上传简历"""
    from src.resume import ResumeAnalyzer
    
    content = await file.read()
    
    analyzer = ResumeAnalyzer()
    resume = await analyzer.analyze_bytes(content, file.filename)
    
    save_path = await analyzer.save_resume(resume)
    
    return {
        "message": "简历上传成功",
        "resume_id": resume.id,
        "profile": resume.profile.model_dump() if resume.profile else None,
        "save_path": str(save_path)
    }


@router.post("/text")
async def analyze_resume_text(
    resume_input: ResumeInput,
    username: str = Depends(verify_credentials)
):
    """分析简历文本"""
    from src.resume import ResumeAnalyzer, Resume
    
    analyzer = ResumeAnalyzer()
    
    resume = Resume(
        id=str(uuid.uuid4()),
        raw_text=resume_input.text,
        filename=resume_input.name or "text_input.txt"
    )
    
    resume.profile = await analyzer.analyze_text(resume_input.text)
    
    save_path = await analyzer.save_resume(resume)
    
    return {
        "message": "简历分析成功",
        "resume_id": resume.id,
        "profile": resume.profile.model_dump() if resume.profile else None,
        "save_path": str(save_path)
    }


@router.get("")
async def list_resumes(username: str = Depends(verify_credentials)):
    """获取所有简历"""
    from src.database import get_unified_db
    
    db = get_unified_db()
    resumes = db.list_resumes()
    
    return [
        {
            "id": r.get("id"),
            "filename": r.get("filename"),
            "created_at": r.get("created_at"),
            "profile": r.get("profile", {})
        }
        for r in resumes
    ]


@router.get("/{resume_id}")
async def get_resume(resume_id: str, username: str = Depends(verify_credentials)):
    """获取单个简历"""
    file_path = RESUMES_DIR / f"{resume_id}.json"
    
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="简历不存在")
    
    async with aiofiles.open(file_path, "r", encoding="utf-8") as f:
        data = json.loads(await f.read())
    
    return data


@router.put("/{resume_id}")
async def update_resume(resume_id: str, request: Request, username: str = Depends(verify_credentials)):
    """更新简历信息"""
    from src.database import get_unified_db
    
    file_path = RESUMES_DIR / f"{resume_id}.json"
    
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="简历不存在")
    
    async with aiofiles.open(file_path, "r", encoding="utf-8") as f:
        data = json.loads(await f.read())
    
    update_data = await request.json()
    
    # 更新 profile
    if "profile" in update_data:
        # 合并更新，而不是完全替换
        existing_profile = data.get("profile", {})
        new_profile = update_data["profile"]
        
        # 浅合并 profile 字段
        for key, value in new_profile.items():
            if value is not None:
                existing_profile[key] = value
        
        data["profile"] = existing_profile
    
    data["updated_at"] = datetime.now().isoformat()
    
    # 保存到文件
    async with aiofiles.open(file_path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(data, ensure_ascii=False, indent=2))
    
    # 同步更新数据库
    db = get_unified_db()
    db.save_resume(data)  # 更新数据库记录
    
    return {"message": "简历已更新", "resume_id": resume_id, "profile": data.get("profile")}


@router.delete("/{resume_id}")
async def delete_resume(resume_id: str, username: str = Depends(verify_credentials)):
    """删除简历"""
    from src.database import get_unified_db
    
    db = get_unified_db()
    
    # 先检查数据库是否存在
    resume_data = db.get_resume(resume_id)
    file_path = RESUMES_DIR / f"{resume_id}.json"
    
    if not resume_data and not file_path.exists():
        raise HTTPException(status_code=404, detail="简历不存在")
    
    # 删除数据库记录
    db.delete_resume(resume_id)
    
    # 删除文件（如果存在）
    if file_path.exists():
        file_path.unlink()
    
    return {"message": "简历已删除", "resume_id": resume_id}


@router.get("/{resume_id}/keywords")
async def get_resume_keywords(resume_id: str, username: str = Depends(verify_credentials)):
    """生成简历搜索关键词"""
    from src.resume import ResumeAnalyzer
    
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    
    if not resume:
        raise HTTPException(status_code=404, detail="简历不存在")
    
    keywords = await analyzer.generate_search_keywords(resume)
    
    return {"keywords": keywords}


@router.post("/{resume_id}/generate-task")
async def generate_task_from_resume(resume_id: str, username: str = Depends(verify_credentials)):
    """基于简历 AI 生成采集任务"""
    from src.llm import get_llm
    
    file_path = RESUMES_DIR / f"{resume_id}.json"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="简历不存在")
    
    async with aiofiles.open(file_path, "r", encoding="utf-8") as f:
        resume_data = json.loads(await f.read())
    
    profile = resume_data.get("profile", {})
    
    resume_info = f"""
姓名: {profile.get('name', '未知')}
工作年限: {profile.get('years_of_experience', '未知')} 年
最高学历: {profile.get('highest_education', '未知')}
期望职位: {profile.get('expected_position', '未知')}
期望薪资: {profile.get('expected_salary', '未知')}
期望地点: {profile.get('expected_location', '未知')}

技能:
{', '.join(profile.get('skills', {}).get('programming_languages', [])) if profile.get('skills') else '未提取'}
{', '.join(profile.get('skills', {}).get('frameworks', [])) if profile.get('skills') else ''}
{', '.join(profile.get('skills', {}).get('tools', [])) if profile.get('skills') else ''}

工作经历:
"""
    
    experiences = profile.get('experience', [])
    for exp in experiences[:3]:
        if isinstance(exp, dict):
            resume_info += f"- {exp.get('company', '')} | {exp.get('title', '')} | {exp.get('duration', '')}\n"
    
    prompt_file = Path(__file__).parent.parent.parent / "llm/prompts/task_generation.txt"
    if prompt_file.exists():
        prompt_template = prompt_file.read_text(encoding="utf-8")
    else:
        prompt_template = """根据以下简历信息，生成一个采集任务配置。
返回 JSON 格式:
{
    "task_name": "任务名称",
    "keywords": ["关键词1", "关键词2"],
    "location": "期望地点",
    "platforms": ["boss", "liepin", "zhaopin"],
    "max_pages": 3,
    "description": "任务描述"
}

简历信息:
{resume_info}
"""
    
    prompt = prompt_template.replace("{resume_info}", resume_info)
    
    try:
        llm = get_llm()
        response = await llm.generate(prompt)
        
        import re
        json_match = re.search(r'\{[\s\S]*\}', response)
        if json_match:
            task_config = json.loads(json_match.group())
            return {"message": "任务配置生成成功", "task": task_config}
        else:
            raise HTTPException(status_code=500, detail="无法解析 LLM 返回的任务配置")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成任务失败: {str(e)}")


@router.post("/{resume_id}/create-task")
async def create_task_from_resume(
    resume_id: str,
    username: str = Depends(verify_credentials)
):
    """基于简历自动创建并保存采集任务"""
    from src.config import CONFIG_FILE
    
    # 先生成任务配置
    task_result = await generate_task_from_resume(resume_id, username)
    task_config = task_result.get("task", {})
    
    if not task_config:
        raise HTTPException(status_code=500, detail="任务生成失败")
    
    # 保存到任务列表
    if CONFIG_FILE.exists():
        async with aiofiles.open(CONFIG_FILE, "r", encoding="utf-8") as f:
            tasks = json.loads(await f.read())
    else:
        tasks = []
    
    new_task = {
        "task_name": task_config.get("task_name", f"简历任务-{resume_id[:8]}"),
        "keywords": task_config.get("keywords", []),
        "location": task_config.get("location"),
        "platforms": task_config.get("platforms", ["boss", "liepin", "zhaopin"]),
        "max_pages": task_config.get("max_pages", 3),
        "description": task_config.get("description", ""),
        "enable_filter": True,
        "filter_threshold": 0.5,
        "fetch_details": True,
        "enabled": True,
        "is_running": False,
        "created_at": datetime.now().isoformat(),
        "source_resume_id": resume_id,
    }
    
    tasks.append(new_task)
    
    async with aiofiles.open(CONFIG_FILE, "w", encoding="utf-8") as f:
        await f.write(json.dumps(tasks, ensure_ascii=False, indent=2))
    
    new_task["id"] = len(tasks) - 1
    return {"message": "任务创建成功", "task": new_task}
