"""
浏览器视图服务
提供实时浏览器截图流
"""

import asyncio
import base64
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any
import uuid

from src.config import STATES_DIR


class BrowserSession:
    """浏览器会话管理"""
    
    # 全局会话存储
    _sessions: Dict[str, 'BrowserSession'] = {}
    _screenshots: Dict[str, str] = {}  # session_id -> base64 screenshot
    _logs: Dict[str, list] = {}  # session_id -> log messages
    _status: Dict[str, str] = {}  # session_id -> status
    
    def __init__(self, session_id: str = None):
        self.session_id = session_id or str(uuid.uuid4())
        self.page = None
        self.browser = None
        self.context = None
        self._running = False
        
        # 注册会话
        BrowserSession._sessions[self.session_id] = self
        BrowserSession._screenshots[self.session_id] = ""
        BrowserSession._logs[self.session_id] = []
        BrowserSession._status[self.session_id] = "初始化中..."
    
    @classmethod
    def get_session(cls, session_id: str) -> Optional['BrowserSession']:
        """获取会话"""
        return cls._sessions.get(session_id)
    
    @classmethod
    def get_screenshot(cls, session_id: str) -> str:
        """获取最新截图"""
        return cls._screenshots.get(session_id, "")
    
    @classmethod
    def get_logs(cls, session_id: str) -> list:
        """获取日志"""
        return cls._logs.get(session_id, [])
    
    @classmethod
    def get_status(cls, session_id: str) -> str:
        """获取状态"""
        return cls._status.get(session_id, "未知")
    
    @classmethod
    def list_sessions(cls) -> list:
        """列出所有活动会话"""
        return [
            {
                "session_id": sid,
                "status": cls._status.get(sid, "未知"),
                "running": cls._sessions.get(sid, None) is not None and cls._sessions[sid]._running
            }
            for sid in cls._sessions.keys()
        ]
    
    def log(self, message: str):
        """添加日志"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        log_entry = f"[{timestamp}] {message}"
        if self.session_id not in BrowserSession._logs:
            BrowserSession._logs[self.session_id] = []
        BrowserSession._logs[self.session_id].append(log_entry)
        # 保留最近100条日志
        if len(BrowserSession._logs[self.session_id]) > 100:
            BrowserSession._logs[self.session_id] = BrowserSession._logs[self.session_id][-100:]
    
    def set_status(self, status: str):
        """设置状态"""
        BrowserSession._status[self.session_id] = status
        self.log(status)
    
    async def update_screenshot(self):
        """更新截图"""
        if self.page:
            try:
                screenshot_bytes = await self.page.screenshot(type="jpeg", quality=60)
                BrowserSession._screenshots[self.session_id] = base64.b64encode(screenshot_bytes).decode()
            except Exception as e:
                pass  # 忽略截图错误
    
    async def start(self):
        """启动浏览器"""
        from playwright.async_api import async_playwright
        
        self._running = True
        self.set_status("正在启动浏览器...")
        
        playwright = await async_playwright().start()
        self.browser = await playwright.chromium.launch(
            headless=True,  # 始终 headless，通过截图显示
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ]
        )
        
        self.context = await self.browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        
        self.page = await self.context.new_page()
        self.set_status("浏览器已启动")
        
        # 启动截图更新循环
        asyncio.create_task(self._screenshot_loop())
    
    async def _screenshot_loop(self):
        """截图更新循环"""
        while self._running:
            await self.update_screenshot()
            await asyncio.sleep(0.5)  # 每0.5秒更新一次
    
    async def stop(self):
        """停止浏览器"""
        self._running = False
        
        if self.context:
            try:
                await self.context.close()
            except:
                pass
        
        if self.browser:
            try:
                await self.browser.close()
            except:
                pass
        
        self.set_status("浏览器已关闭")
        
        # 清理会话
        if self.session_id in BrowserSession._sessions:
            del BrowserSession._sessions[self.session_id]
    
    async def navigate(self, url: str):
        """导航到页面"""
        if self.page:
            self.set_status(f"正在导航到: {url}")
            await self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await self.update_screenshot()
    
    async def login_platform(self, platform: str):
        """登录平台"""
        from src.config import PLATFORM_URLS, PLATFORM_STATES
        
        url = PLATFORM_URLS.get(platform)
        if not url:
            self.set_status(f"不支持的平台: {platform}")
            return
        
        self.set_status(f"正在打开 {platform} 登录页面...")
        await self.navigate(url)
        
        self.set_status(f"请在页面中完成登录操作，登录后点击'保存状态'按钮")
    
    async def save_login_state(self, platform: str):
        """保存登录状态"""
        from src.config import PLATFORM_STATES
        
        if not self.context:
            self.set_status("浏览器未启动")
            return False
        
        state_file = PLATFORM_STATES.get(platform)
        if not state_file:
            self.set_status(f"不支持的平台: {platform}")
            return False
        
        self.set_status("正在保存登录状态...")
        
        # 保存 cookies 和 storage
        state = await self.context.storage_state()
        
        state_file.parent.mkdir(parents=True, exist_ok=True)
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(state, f)
        
        self.set_status(f"{platform} 登录状态已保存")
        return True
    
    async def run_scrape_task(self, task_config: dict):
        """运行采集任务（使用实际的采集器）"""
        from src.scrapers import get_scraper
        from src.config import RUN_HEADLESS
        from src.utils import log_time
        
        platforms = task_config.get("platforms", ["boss"])
        keywords = task_config.get("keywords", [])
        locations = task_config.get("locations", [])
        location = task_config.get("location") or (locations[0] if locations else None)
        max_pages = task_config.get("max_pages", 3)
        task_name = task_config.get("task_name", "采集任务")
        
        self.set_status(f"开始执行任务: {task_name}")
        total_jobs = 0
        
        for platform in platforms:
            self.set_status(f"正在采集平台: {platform}")
            self.log(f"\n--- 采集平台: {platform} ---")
            
            try:
                # 使用实际的采集器
                scraper = get_scraper(platform)
                
                # 启动采集器（headless模式，通过截图显示）
                self.log(f"启动 {platform} 采集器...")
                await scraper.start(headless=True)
                self.log(f"{platform} 采集器启动完成")
                
                # 绑定页面用于截图（如果可能）
                if hasattr(scraper, '_page') and scraper._page:
                    # 更新截图使用采集器的页面
                    self._scraper_page = scraper._page
                
                try:
                    # 检查登录状态
                    if await scraper.is_logged_in():
                        self.log(f"{platform} 已登录")
                    else:
                        self.log(f"警告: {platform} 未登录，尝试继续采集...")
                    
                    # 采集每个关键词
                    for keyword in keywords:
                        self.set_status(f"[{platform}] 搜索: {keyword}")
                        self.log(f"搜索关键词: {keyword}")
                        
                        jobs = await scraper.search_jobs(
                            keyword=keyword,
                            location=location,
                            max_pages=max_pages
                        )
                        
                        total_jobs += len(jobs)
                        self.log(f"关键词 '{keyword}' 采集到 {len(jobs)} 个岗位")
                        
                        # 更新截图
                        if hasattr(scraper, '_page') and scraper._page:
                            try:
                                screenshot_bytes = await scraper._page.screenshot(type="jpeg", quality=60)
                                BrowserSession._screenshots[self.session_id] = base64.b64encode(screenshot_bytes).decode()
                            except:
                                pass
                        
                except Exception as e:
                    self.log(f"平台 {platform} 采集出错: {e}")
                    
                finally:
                    # 停止采集器
                    self.log(f"停止 {platform} 采集器...")
                    await scraper.stop()
                    self.log(f"{platform} 采集器已停止")
                    
            except Exception as e:
                self.log(f"启动 {platform} 采集器失败: {e}")
        
        self.set_status(f"任务完成，共采集 {total_jobs} 个岗位")
        self.log(f"\n任务完成，共采集 {total_jobs} 个岗位")
        
        return total_jobs


# 全局浏览器会话管理
browser_sessions: Dict[str, BrowserSession] = {}
