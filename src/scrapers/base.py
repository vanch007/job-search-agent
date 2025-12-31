"""
采集器基类
参考 ai-goofish-monitor 架构设计
"""

import asyncio
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, List, Dict, Any

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    Playwright,
)

from src.resume.models import Job
from src.utils import random_sleep, log_time


class BaseScraper(ABC):
    """采集器基类"""
    
    def __init__(self, platform_name: str, state_file: Path):
        """
        初始化采集器
        
        Args:
            platform_name: 平台名称
            state_file: 登录状态文件路径
        """
        self.platform_name = platform_name
        self.state_file = state_file
        
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        
        self._is_started = False
    
    @property
    @abstractmethod
    def base_url(self) -> str:
        """平台基础 URL"""
        pass
    
    async def start(self, headless: bool = True):
        """
        启动浏览器
        
        Args:
            headless: 是否无头模式
        """
        if self._is_started:
            return
        
        log_time(f"启动 {self.platform_name} 采集器...")
        
        self._playwright = await async_playwright().start()
        
        # 启动浏览器
        self._browser = await self._playwright.chromium.launch(
            headless=headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ]
        )
        
        # 创建上下文，加载登录状态
        storage_state = None
        if self.state_file.exists():
            storage_state = str(self.state_file)
            log_time(f"加载登录状态: {self.state_file}")
        
        self._context = await self._browser.new_context(
            storage_state=storage_state,
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1680, "height": 1050},  # 16:10 比例，适配 MacBook Pro 16"
        )
        
        # 添加反检测脚本
        await self._context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
        """)
        
        self._page = await self._context.new_page()
        self._is_started = True
        
        log_time(f"{self.platform_name} 采集器启动完成")
    
    async def stop(self):
        """停止浏览器"""
        if not self._is_started:
            return
        
        log_time(f"停止 {self.platform_name} 采集器...")
        
        if self._page:
            await self._page.close()
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        
        self._is_started = False
        log_time(f"{self.platform_name} 采集器已停止")
    
    async def save_login_state(self):
        """保存登录状态"""
        if self._context:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            await self._context.storage_state(path=str(self.state_file))
            log_time(f"登录状态已保存: {self.state_file}")
    
    async def is_logged_in(self) -> bool:
        """
        检查是否已登录
        子类应该重写此方法实现具体检查逻辑
        """
        return self.state_file.exists()
    
    @abstractmethod
    async def login(self):
        """
        登录平台
        需要用户在无头模式下手动登录，然后保存状态
        """
        pass
    
    @abstractmethod
    async def search_jobs(
        self,
        keyword: str,
        location: str = None,
        salary_min: int = None,
        salary_max: int = None,
        experience: str = None,
        education: str = None,
        max_pages: int = 3,
    ) -> List[Job]:
        """
        搜索岗位
        
        Args:
            keyword: 搜索关键词
            location: 工作地点
            salary_min: 最低薪资
            salary_max: 最高薪资
            experience: 工作经验要求
            education: 学历要求
            max_pages: 最大页数
        
        Returns:
            岗位列表
        """
        pass
    
    @abstractmethod
    async def get_job_detail(self, job_url: str) -> Optional[Job]:
        """
        获取岗位详情
        
        Args:
            job_url: 岗位链接
        
        Returns:
            岗位详情或 None
        """
        pass
    
    async def navigate(self, url: str, wait_for: str = "domcontentloaded"):
        """
        导航到指定 URL
        
        Args:
            url: 目标 URL
            wait_for: 等待条件
        """
        log_time(f"导航到: {url}")
        await self._page.goto(url, wait_until=wait_for, timeout=60000)
        await random_sleep(1, 3)
    
    async def wait_for_selector(self, selector: str, timeout: int = 10000):
        """等待元素出现"""
        await self._page.wait_for_selector(selector, timeout=timeout)
    
    async def click(self, selector: str, **kwargs):
        """点击元素"""
        await self._page.click(selector, **kwargs)
        await random_sleep(0.5, 1.5)
    
    async def fill(self, selector: str, value: str, **kwargs):
        """填充输入框"""
        await self._page.fill(selector, value, **kwargs)
        await random_sleep(0.3, 0.8)
    
    async def get_text(self, selector: str) -> str:
        """获取元素文本"""
        element = await self._page.query_selector(selector)
        if element:
            return await element.text_content()
        return ""
    
    async def get_attribute(self, selector: str, attribute: str) -> str:
        """获取元素属性"""
        element = await self._page.query_selector(selector)
        if element:
            return await element.get_attribute(attribute)
        return ""
    
    async def scroll_to_bottom(self):
        """滚动到页面底部"""
        await self._page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await random_sleep(1, 2)
    
    async def take_screenshot(self, path: str):
        """截图"""
        await self._page.screenshot(path=path)
    
    async def check_verification(self) -> tuple[bool, str]:
        """
        检测是否遇到验证码/反爬验证
        
        Returns:
            (is_blocked, message): 是否被阻塞及提示信息
        """
        # 通用验证码/弹窗选择器
        verification_selectors = [
            ".dialog-wrap",           # Boss 验证弹窗
            ".captcha-wrap",          # 通用验证码
            ".verify-wrap",           # 验证弹窗
            ".slider-verify",         # 滑块验证
            "#captcha",               # 验证码容器
            ".geetest_panel",         # 极验验证
            ".nc-container",          # 阿里滑块
            "[class*='captcha']",     # 通用验证码类
            "[class*='verify']",      # 通用验证类
        ]
        
        for selector in verification_selectors:
            try:
                element = await self._page.query_selector(selector)
                if element:
                    is_visible = await element.is_visible()
                    if is_visible:
                        log_time(f"⚠️ 检测到验证弹窗: {selector}")
                        return True, f"检测到验证弹窗，请手动完成验证"
            except:
                pass
        
        # 检查页面是否有登录提示（session过期）
        try:
            page_content = await self._page.content()
            
            # 先检查是否已登录（有这些标志说明已登录，不应提示登录）
            logged_in_keywords = ["退出", "个人中心", "你好，", "我的猎聘", "我的简历", "我的投递"]
            is_logged_in = any(kw in page_content for kw in logged_in_keywords)
            
            if not is_logged_in:
                login_keywords = ["请登录", "登录后", "请先登录", "login required"]
                for keyword in login_keywords:
                    if keyword.lower() in page_content.lower():
                        log_time(f"⚠️ 检测到登录要求")
                        return True, "登录状态可能已过期，请重新登录"
        except:
            pass
        
        return False, ""
    
    async def wait_for_content_or_verification(
        self, 
        content_selector: str, 
        timeout: int = 15000,
        check_interval: int = 1000,
        max_retries: int = 3
    ) -> tuple[bool, str]:
        """
        智能等待：等待内容加载，同时检测验证码
        
        Args:
            content_selector: 期望的内容选择器
            timeout: 单次等待超时（毫秒）
            check_interval: 检查验证码间隔（毫秒）
            max_retries: 最大重试次数
            
        Returns:
            (success, message): 是否成功加载及消息
        """
        for attempt in range(max_retries):
            try:
                # 先检查是否有验证码
                is_blocked, block_msg = await self.check_verification()
                if is_blocked:
                    log_time(f"[等待] {block_msg} - 等待用户处理...")
                    # 给用户60秒处理验证
                    try:
                        await self._page.wait_for_selector(
                            content_selector, 
                            timeout=60000
                        )
                        log_time("[等待] 验证已完成，继续采集")
                        return True, "验证已完成"
                    except:
                        log_time("[等待] 验证超时")
                        return False, "验证超时，请重试"
                
                # 尝试等待内容
                await self._page.wait_for_selector(content_selector, timeout=timeout)
                return True, "内容已加载"
                
            except Exception as e:
                # 超时，再次检查是否被验证阻塞
                is_blocked, block_msg = await self.check_verification()
                if is_blocked:
                    log_time(f"[等待] 检测到验证: {block_msg}")
                    # 等待用户处理验证
                    try:
                        await self._page.wait_for_selector(
                            content_selector, 
                            timeout=60000
                        )
                        return True, "验证已完成"
                    except:
                        return False, "验证处理超时"
                
                if attempt < max_retries - 1:
                    log_time(f"[等待] 第 {attempt + 1} 次尝试失败，重试中...")
                    await random_sleep(2, 4)
                else:
                    log_time(f"[等待] 加载超时: {content_selector}")
                    return False, f"内容加载超时: {content_selector}"
        
        return False, "加载失败"
    
    async def ensure_logged_in(self) -> bool:
        """
        确保仍处于登录状态
        子类可重写以实现平台特定的检查
        """
        return await self.is_logged_in()
    
    def save_jobs(self, jobs: List[Job], keyword: str):
        """保存岗位数据到 JSONL 文件"""
        from src.config import JOBS_DIR
        from src.utils import save_to_jsonl
        
        safe_keyword = keyword.replace(" ", "_").replace("/", "_")
        output_file = JOBS_DIR / f"{self.platform_name}_{safe_keyword}.jsonl"
        
        for job in jobs:
            save_to_jsonl(job.to_dict(), output_file)
        
        log_time(f"保存了 {len(jobs)} 个岗位到 {output_file}")
    
    async def __aenter__(self):
        """异步上下文管理器入口"""
        from src.config import RUN_HEADLESS
        await self.start(headless=RUN_HEADLESS)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """异步上下文管理器出口"""
        await self.stop()
