"""
平台登录相关 API 路由
"""

import json
import subprocess
import sys
import time

from fastapi import APIRouter, Depends, HTTPException

from src.api.dependencies import verify_credentials
from src.config import PLATFORM_STATES

router = APIRouter(prefix="/api/platforms", tags=["platforms"])


@router.get("")
async def get_platforms(username: str = Depends(verify_credentials)):
    """获取平台登录状态"""
    platforms = []
    for platform, state_file in PLATFORM_STATES.items():
        is_logged_in = False
        if state_file.exists():
            try:
                stat = state_file.stat()
                if time.time() - stat.st_mtime < 7 * 24 * 3600:
                    with open(state_file, 'r') as f:
                        data = json.load(f)
                        cookies = data.get('cookies', [])
                        if cookies and len(cookies) > 0:
                            is_logged_in = True
            except:
                pass

        platforms.append({
            "id": platform,
            "name": {"boss": "Boss直聘", "liepin": "猎聘", "zhaopin": "智联招聘"}.get(platform, platform),
            "logged_in": is_logged_in,
            "state_file": str(state_file)
        })
    
    return platforms


@router.post("/{platform}/login")
async def start_platform_login(platform: str, username: str = Depends(verify_credentials)):
    """启动平台登录（弹出真实浏览器窗口供用户交互）"""
    valid_platforms = ["boss", "liepin", "zhaopin"]
    if platform not in valid_platforms:
        raise HTTPException(status_code=400, detail=f"不支持的平台: {platform}")
    
    process = subprocess.Popen(
        [sys.executable, "main.py", "login", "--platform", platform],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    
    return {
        "message": f"已弹出 {platform} 登录窗口，请在浏览器中完成登录操作（扫码或账号密码），登录完成后会自动保存状态",
        "platform": platform,
        "pid": process.pid
    }


@router.post("/{platform}/open")
async def start_browser_session(platform: str, username: str = Depends(verify_credentials)):
    """打开浏览器查看平台状态"""
    valid_platforms = ["boss", "liepin", "zhaopin"]
    if platform not in valid_platforms:
        raise HTTPException(status_code=400, detail=f"不支持的平台: {platform}")
    
    process = subprocess.Popen(
        [sys.executable, "main.py", "browser", "--platform", platform],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    
    return {
        "message": f"已打开 {platform} 浏览器窗口",
        "platform": platform,
        "pid": process.pid
    }



@router.delete("/{platform}/logout")
async def logout_platform(platform: str, username: str = Depends(verify_credentials)):
    """清除平台登录状态"""
    if platform not in PLATFORM_STATES:
        raise HTTPException(status_code=400, detail=f"不支持的平台: {platform}")
    
    state_file = PLATFORM_STATES[platform]
    if state_file.exists():
        state_file.unlink()
        return {"message": f"{platform} 登录状态已清除"}
    else:
        return {"message": f"{platform} 未登录"}
