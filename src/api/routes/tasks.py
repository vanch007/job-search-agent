"""
任务管理相关 API 路由
"""

import json
import os
import subprocess
import sys
import threading
from datetime import datetime
from typing import Optional

import aiofiles
from fastapi import APIRouter, Depends, HTTPException

from src.api.dependencies import verify_credentials
from src.api.models import TaskCreate, TaskUpdate, TaskRunOptions
from src.config import CONFIG_FILE

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

# 全局状态
running_tasks = {}  # task_id -> process
task_logs = {}  # task_id -> list of log lines


def capture_task_output(task_id: str, process):
    """在后台线程中捕获子进程输出，同时打印到终端"""
    
    def read_output():
        try:
            for line in iter(process.stdout.readline, b''):
                if line:
                    decoded_line = line.decode('utf-8', errors='ignore').strip()
                    if decoded_line:
                        # 同时打印到终端
                        print(decoded_line, flush=True)
                        
                        if task_id not in task_logs:
                            task_logs[task_id] = []
                        task_logs[task_id].append(decoded_line)
                        if len(task_logs[task_id]) > 100:
                            task_logs[task_id] = task_logs[task_id][-100:]
                if process.poll() is not None:
                    break
            stderr = process.stderr.read()
            if stderr:
                for line in stderr.decode('utf-8', errors='ignore').strip().split('\n'):
                    if line:
                        # 同时打印错误到终端
                        print(f"[ERROR] {line}", flush=True)
                        
                        if task_id not in task_logs:
                            task_logs[task_id] = []
                        task_logs[task_id].append(f"[ERROR] {line}")
        except Exception as e:
            print(f"[系统] 日志捕获出错: {e}", flush=True)
            if task_id not in task_logs:
                task_logs[task_id] = []
            task_logs[task_id].append(f"[系统] 日志捕获出错: {e}")
    
    thread = threading.Thread(target=read_output, daemon=True)
    thread.start()


@router.get("")
async def get_tasks(username: str = Depends(verify_credentials)):
    """获取所有任务"""
    if not CONFIG_FILE.exists():
        return []
    
    async with aiofiles.open(CONFIG_FILE, "r", encoding="utf-8") as f:
        content = await f.read()
        tasks = json.loads(content)
    
    for i, task in enumerate(tasks):
        task["id"] = i
        task["is_running"] = str(i) in running_tasks
    
    return tasks


@router.post("")
async def create_task(task: TaskCreate, username: str = Depends(verify_credentials)):
    """创建新任务"""
    if CONFIG_FILE.exists():
        async with aiofiles.open(CONFIG_FILE, "r", encoding="utf-8") as f:
            tasks = json.loads(await f.read())
    else:
        tasks = []
    
    new_task = task.model_dump()
    new_task["enabled"] = True
    new_task["is_running"] = False
    new_task["created_at"] = datetime.now().isoformat()
    
    tasks.append(new_task)
    
    async with aiofiles.open(CONFIG_FILE, "w", encoding="utf-8") as f:
        await f.write(json.dumps(tasks, ensure_ascii=False, indent=2))
    
    new_task["id"] = len(tasks) - 1
    return {"message": "任务创建成功", "task": new_task}


@router.post("/generate-from-resume")
async def generate_task_from_resume(
    resume_id: str,
    auto_create: bool = False,
    username: str = Depends(verify_credentials)
):
    """
    根据简历自动生成任务配置（简历-任务闭环）
    
    Args:
        resume_id: 简历ID
        auto_create: 是否自动创建任务（默认只返回配置供预览）
    
    Returns:
        生成的任务配置
    """
    from src.resume import ResumeAnalyzer
    
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    
    if not resume:
        raise HTTPException(status_code=404, detail=f"简历 {resume_id} 不存在")
    
    # 生成任务配置
    task_config = await analyzer.analyze_and_generate_task(resume)
    
    if auto_create:
        # 自动创建任务
        if CONFIG_FILE.exists():
            async with aiofiles.open(CONFIG_FILE, "r", encoding="utf-8") as f:
                tasks = json.loads(await f.read())
        else:
            tasks = []
        
        new_task = task_config.copy()
        new_task["enabled"] = True
        new_task["is_running"] = False
        new_task["created_at"] = datetime.now().isoformat()
        
        tasks.append(new_task)
        
        async with aiofiles.open(CONFIG_FILE, "w", encoding="utf-8") as f:
            await f.write(json.dumps(tasks, ensure_ascii=False, indent=2))
        
        new_task["id"] = len(tasks) - 1
        return {
            "message": "任务已自动创建",
            "task": new_task,
            "resume_name": resume.filename
        }
    
    return {
        "message": "任务配置已生成（预览）",
        "task_config": task_config,
        "resume_name": resume.filename,
        "hint": "传入 auto_create=true 自动创建任务"
    }

@router.put("/{task_id}")
async def update_task(task_id: int, update: TaskUpdate, username: str = Depends(verify_credentials)):
    """更新任务"""
    if not CONFIG_FILE.exists():
        raise HTTPException(status_code=404, detail="配置文件不存在")
    
    async with aiofiles.open(CONFIG_FILE, "r", encoding="utf-8") as f:
        tasks = json.loads(await f.read())
    
    if task_id >= len(tasks):
        raise HTTPException(status_code=404, detail="任务不存在")
    
    update_data = update.model_dump(exclude_unset=True)
    
    if "name" in update_data:
        update_data["task_name"] = update_data.pop("name")
    
    tasks[task_id].update(update_data)
    
    async with aiofiles.open(CONFIG_FILE, "w", encoding="utf-8") as f:
        await f.write(json.dumps(tasks, ensure_ascii=False, indent=2))
    
    return {"message": "任务更新成功", "task": tasks[task_id]}


@router.delete("/{task_id}")
async def delete_task(task_id: int, username: str = Depends(verify_credentials)):
    """删除任务"""
    if not CONFIG_FILE.exists():
        raise HTTPException(status_code=404, detail="配置文件不存在")
    
    async with aiofiles.open(CONFIG_FILE, "r", encoding="utf-8") as f:
        tasks = json.loads(await f.read())
    
    if task_id >= len(tasks):
        raise HTTPException(status_code=404, detail="任务不存在")
    
    deleted = tasks.pop(task_id)
    
    async with aiofiles.open(CONFIG_FILE, "w", encoding="utf-8") as f:
        await f.write(json.dumps(tasks, ensure_ascii=False, indent=2))
    
    return {"message": "任务删除成功", "task": deleted}


@router.post("/{task_id}/run")
async def run_task(
    task_id: int,
    options: Optional[TaskRunOptions] = None,
    username: str = Depends(verify_credentials)
):
    """运行任务（支持可视化浏览器）"""
    if str(task_id) in running_tasks:
        raise HTTPException(status_code=400, detail="任务正在运行中")
    
    if not CONFIG_FILE.exists():
        raise HTTPException(status_code=404, detail="配置文件不存在")
    
    async with aiofiles.open(CONFIG_FILE, "r", encoding="utf-8") as f:
        tasks = json.loads(await f.read())
    
    if task_id >= len(tasks):
        raise HTTPException(status_code=404, detail="任务不存在")
    
    headless = options.headless if options else False
    
    env = os.environ.copy()
    env["RUN_HEADLESS"] = "true" if headless else "false"
    
    process = subprocess.Popen(
        [sys.executable, "main.py", "scrape", "--task-id", str(task_id)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env
    )
    
    running_tasks[str(task_id)] = process
    
    task_logs[str(task_id)] = [f"任务启动中...（{'后台模式' if headless else '可视化模式'}）"]
    capture_task_output(str(task_id), process)
    
    mode_text = "后台模式" if headless else "可视化模式"
    return {"message": f"任务已启动（{mode_text}）", "task_id": task_id, "headless": headless}


@router.post("/{task_id}/stop")
async def stop_task(task_id: int, username: str = Depends(verify_credentials)):
    """停止任务"""
    if str(task_id) not in running_tasks:
        raise HTTPException(status_code=400, detail="任务未在运行")
    
    process = running_tasks.pop(str(task_id))
    process.terminate()
    
    return {"message": "任务已停止", "task_id": task_id}


@router.get("/{task_id}/logs")
async def get_task_logs(task_id: int, username: str = Depends(verify_credentials)):
    """获取任务日志"""
    task_id_str = str(task_id)
    
    is_running = task_id_str in running_tasks
    if is_running:
        process = running_tasks[task_id_str]
        if process.poll() is not None:
            running_tasks.pop(task_id_str, None)
            is_running = False
    
    logs = task_logs.get(task_id_str, [])
    
    return {
        "task_id": task_id,
        "is_running": is_running,
        "logs": logs[-50:],
        "total_lines": len(logs)
    }
