"""
Job Search Agent - Web Server
FastAPI 后端服务（重构后的精简版本）
"""

import logging

from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from contextlib import asynccontextmanager

from src.api.dependencies import verify_credentials

# 导入路由模块
from src.api.routes import browser, platforms, tasks, resume, jobs, matches, status


# --- 应用生命周期 ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    print("[Server] 正在初始化服务...")
    try:
        from src.llm import init_llm
        init_llm()
    except Exception as e:
        print(f"[Server] LLM 初始化失败: {e}")
    print("[Server] 服务初始化完成")
    
    yield
    
    print("[Server] 服务关闭")


# --- 应用初始化 ---
app = FastAPI(
    title="Job Search Agent",
    description="智能求职助手 - 多平台招聘信息采集与智能分析",
    version="0.2.0",
    lifespan=lifespan
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 静态文件和模板
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


# --- 注册 API 路由 ---
app.include_router(browser.router)
app.include_router(platforms.router)
app.include_router(tasks.router)
app.include_router(resume.router)
app.include_router(jobs.router)
app.include_router(matches.router)
app.include_router(status.router)


# --- 页面路由 ---
@app.get("/", response_class=HTMLResponse)
async def index(request: Request, username: str = Depends(verify_credentials)):
    """首页"""
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/tasks", response_class=HTMLResponse)
async def tasks_page(request: Request, username: str = Depends(verify_credentials)):
    """任务管理页面"""
    return templates.TemplateResponse("tasks.html", {"request": request})


@app.get("/resume", response_class=HTMLResponse)
async def resume_page(request: Request, username: str = Depends(verify_credentials)):
    """简历管理页面"""
    return templates.TemplateResponse("resume.html", {"request": request})


@app.get("/jobs", response_class=HTMLResponse)
async def jobs_page(request: Request, username: str = Depends(verify_credentials)):
    """岗位列表页面"""
    return templates.TemplateResponse("jobs.html", {"request": request})


@app.get("/matches", response_class=HTMLResponse)
async def matches_page(request: Request, username: str = Depends(verify_credentials)):
    """匹配结果页面"""
    return templates.TemplateResponse("matches.html", {"request": request})


@app.get("/login-platform", response_class=HTMLResponse)
async def login_platform_page(request: Request, username: str = Depends(verify_credentials)):
    """平台登录页面"""
    return templates.TemplateResponse("login_platform.html", {"request": request})


@app.get("/browser", response_class=HTMLResponse)
async def browser_view_page(request: Request, username: str = Depends(verify_credentials)):
    """浏览器视图页面"""
    return templates.TemplateResponse("browser.html", {"request": request})


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_page(request: Request, username: str = Depends(verify_credentials)):
    """仪表盘页面"""
    return templates.TemplateResponse("dashboard.html", {"request": request})


@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request, username: str = Depends(verify_credentials)):
    """设置页面"""
    return templates.TemplateResponse("settings.html", {"request": request})


# --- 启动 ---
if __name__ == "__main__":
    import uvicorn
    import webbrowser
    import threading
    import time
    
    def open_browser():
        time.sleep(1.5)  # 等待服务器启动
        print("[Server] 正在自动打开浏览器: http://localhost:8000")
        webbrowser.open("http://localhost:8000")
    
    # 在新线程中启动浏览器打开逻辑
    threading.Thread(target=open_browser, daemon=True).start()
    
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="warning",
        access_log=False,
    )
