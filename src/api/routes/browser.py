"""
浏览器会话相关 API 路由
"""

import asyncio
import json
from typing import Optional

import aiofiles
from fastapi import APIRouter, Depends, HTTPException

from src.api.dependencies import verify_credentials
from src.config import CONFIG_FILE

router = APIRouter(prefix="/api/browser", tags=["browser"])


@router.post("/start")
async def start_browser_session(
    platform: Optional[str] = None,
    task_id: Optional[int] = None,
    username: str = Depends(verify_credentials)
):
    """启动浏览器会话"""
    from src.browser_view import BrowserSession
    
    session = BrowserSession()
    
    # 异步启动浏览器
    asyncio.create_task(_run_browser_session(session, platform, task_id))
    
    return {
        "session_id": session.session_id,
        "message": "浏览器会话已启动"
    }


async def _run_browser_session(session, platform: str = None, task_id: int = None):
    """运行浏览器会话"""
    try:
        await session.start()
        
        if platform:
            await session.login_platform(platform)
        elif task_id is not None:
            if CONFIG_FILE.exists():
                async with aiofiles.open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    tasks = json.loads(await f.read())
                if task_id < len(tasks):
                    await session.run_scrape_task(tasks[task_id])
    except Exception as e:
        session.log(f"错误: {str(e)}")
        session.set_status(f"错误: {str(e)}")


@router.get("/sessions")
async def list_browser_sessions(username: str = Depends(verify_credentials)):
    """获取所有浏览器会话"""
    from src.browser_view import BrowserSession
    return BrowserSession.list_sessions()


@router.get("/{session_id}")
async def get_browser_session(session_id: str, username: str = Depends(verify_credentials)):
    """获取浏览器会话信息"""
    from src.browser_view import BrowserSession
    
    return {
        "session_id": session_id,
        "status": BrowserSession.get_status(session_id),
        "logs": BrowserSession.get_logs(session_id)[-20:],
    }


@router.get("/{session_id}/screenshot")
async def get_browser_screenshot(session_id: str, username: str = Depends(verify_credentials)):
    """获取浏览器截图"""
    from src.browser_view import BrowserSession
    
    screenshot = BrowserSession.get_screenshot(session_id)
    return {
        "session_id": session_id,
        "screenshot": screenshot
    }


@router.post("/{session_id}/navigate")
async def browser_navigate(
    session_id: str,
    url: str,
    username: str = Depends(verify_credentials)
):
    """浏览器导航"""
    from src.browser_view import BrowserSession
    
    session = BrowserSession.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    
    await session.navigate(url)
    return {"message": f"已导航到 {url}"}


@router.post("/{session_id}/save-state")
async def browser_save_state(
    session_id: str,
    platform: str,
    username: str = Depends(verify_credentials)
):
    """保存浏览器登录状态"""
    from src.browser_view import BrowserSession
    
    session = BrowserSession.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    
    success = await session.save_login_state(platform)
    if success:
        return {"message": f"{platform} 登录状态已保存"}
    else:
        raise HTTPException(status_code=500, detail="保存失败")


@router.post("/{session_id}/stop")
async def stop_browser_session(session_id: str, username: str = Depends(verify_credentials)):
    """停止浏览器会话"""
    from src.browser_view import BrowserSession
    
    session = BrowserSession.get_session(session_id)
    if session:
        await session.stop()
        return {"message": "浏览器会话已停止"}
    else:
        return {"message": "会话不存在或已停止"}
