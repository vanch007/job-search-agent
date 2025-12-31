#!/usr/bin/env python3
"""
Job Search Agent - 智能求职助手
命令行入口
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent))

from src.config import CONFIG_FILE, RUN_HEADLESS
from src.utils import log_time


async def run_task(task_id: int = None, task_config: dict = None):
    """运行采集任务"""
    from src.scrapers import get_scraper
    from src.resume.models import Job
    
    if task_id is not None:
        # 从配置文件加载任务
        if not CONFIG_FILE.exists():
            log_time(f"错误: 配置文件 {CONFIG_FILE} 不存在")
            return
        
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            tasks = json.load(f)
        
        if task_id >= len(tasks):
            log_time(f"错误: 任务 ID {task_id} 不存在")
            return
        
        task_config = tasks[task_id]
    
    if not task_config:
        log_time("错误: 未提供任务配置")
        return
    
    log_time(f"开始执行任务: {task_config.get('task_name', '未命名')}")
    
    all_jobs = []
    platforms = task_config.get("platforms", ["boss"])
    keywords = task_config.get("keywords", [])
    location = task_config.get("location")
    max_pages = task_config.get("max_pages", 3)
    
    log_time(f"[并行采集] 启动 {len(platforms)} 个平台并行采集...")
    
    async def scrape_single_platform(platform: str):
        """单平台采集任务"""
        platform_jobs = []
        log_time(f"\n--- [{platform}] 开始采集 ---")
        
        try:
            scraper = get_scraper(platform)
            
            async with scraper:
                # 检查登录状态
                if not await scraper.is_logged_in():
                    log_time(f"警告: {platform} 未登录，尝试继续采集...")
                
                for keyword in keywords:
                    log_time(f"[{platform}] 搜索关键词: {keyword}")
                    jobs = await scraper.search_jobs(
                        keyword=keyword,
                        location=location,
                        max_pages=max_pages
                    )
                    platform_jobs.extend(jobs)
                    log_time(f"[{platform}] 关键词 '{keyword}' 采集到 {len(jobs)} 个岗位")
        
        except Exception as e:
            log_time(f"[{platform}] 采集出错: {e}")
        
        log_time(f"--- [{platform}] 完成，共 {len(platform_jobs)} 个岗位 ---")
        return platform_jobs
    
    # 并行执行所有平台采集
    import asyncio
    results = await asyncio.gather(
        *[scrape_single_platform(p) for p in platforms],
        return_exceptions=True
    )
    
    # 合并结果
    for i, result in enumerate(results):
        platform = platforms[i]
        if isinstance(result, Exception):
            log_time(f"[{platform}] 采集失败: {result}")
        elif result:
            all_jobs.extend(result)
            log_time(f"[{platform}] 贡献 {len(result)} 个岗位")
    
    log_time(f"\n[并行采集] 任务完成，共采集 {len(all_jobs)} 个岗位")
    return all_jobs


async def run_match(resume_id: str, min_score: int = 50):
    """运行岗位匹配"""
    from src.resume import ResumeAnalyzer
    from src.resume.models import Job
    from src.matching import JobMatcher
    from src.utils import load_from_jsonl
    from src.config import JOBS_DIR
    
    # 加载简历
    analyzer = ResumeAnalyzer()
    resume = await analyzer.load_resume(resume_id)
    
    if not resume:
        log_time(f"错误: 简历 {resume_id} 不存在")
        return
    
    log_time(f"已加载简历: {resume.filename or resume_id}")
    
    # 加载所有岗位
    jobs = []
    for file_path in JOBS_DIR.glob("*.jsonl"):
        job_data = load_from_jsonl(file_path)
        for j in job_data:
            jobs.append(Job(**j))
    
    if not jobs:
        log_time("错误: 没有可匹配的岗位，请先运行采集任务")
        return
    
    log_time(f"加载了 {len(jobs)} 个岗位")
    
    # 执行匹配
    matcher = JobMatcher()
    results = await matcher.match_and_rank(resume, jobs, min_score=min_score)
    
    # 保存结果
    output_file = matcher.save_results(results, resume_id=resume_id)
    
    # 生成报告
    report = matcher.generate_report(results)
    report_file = output_file.with_suffix(".md")
    report_file.write_text(report, encoding="utf-8")
    
    log_time(f"匹配报告已保存: {report_file}")
    
    # 打印摘要
    print("\n" + "=" * 50)
    print("匹配结果摘要")
    print("=" * 50)
    
    for i, result in enumerate(results[:5], 1):
        emoji = "🟢" if result.score >= 80 else ("🟡" if result.score >= 60 else "🔴")
        print(f"\n{i}. {emoji} {result.job.title}")
        print(f"   公司: {result.job.company}")
        print(f"   匹配度: {result.score}分 ({result.match_level})")
        print(f"   薪资: {result.job.salary or '面议'}")


async def run_login(platform: str):
    """登录平台"""
    from src.scrapers import get_scraper
    
    log_time(f"启动 {platform} 登录流程...")
    
    scraper = get_scraper(platform)
    
    # 使用非 headless 模式登录
    await scraper.start(headless=False)
    
    try:
        await scraper.login()
    finally:
        await scraper.stop()
    
    log_time("登录流程完成")


async def run_open_browser(platform: str):
    """打开浏览器并保持开启"""
    from src.scrapers import get_scraper
    import asyncio
    
    log_time(f"打开 {platform} 浏览器窗口...")
    
    scraper = get_scraper(platform)
    
    # 使用非 headless 模式启动
    await scraper.start(headless=False)
    
    # 导航到首页
    await scraper.navigate(scraper.base_url)
    
    log_time(f"{platform} 浏览器已打开，按 Ctrl+C 关闭")
    
    try:
        # 保持运行直到手动关闭
        while True:
            await asyncio.sleep(1)
            # 简单检查（如果想更严谨可以检查 browser.isConnected()）
    except KeyboardInterrupt:
        pass
    except Exception as e:
        log_time(f"运行时错误: {e}")
    finally:
        await scraper.stop()


async def analyze_resume(file_path: str):
    """分析简历"""
    from src.resume import ResumeAnalyzer
    
    log_time(f"分析简历: {file_path}")
    
    analyzer = ResumeAnalyzer()
    resume = await analyzer.analyze_file(file_path)
    
    # 保存
    save_path = await analyzer.save_resume(resume)
    log_time(f"简历已保存: {save_path}")
    
    # 输出分析结果
    if resume.profile:
        print("\n" + "=" * 50)
        print("简历分析结果")
        print("=" * 50)
        print(f"姓名: {resume.profile.name or '未提取'}")
        print(f"工作年限: {resume.profile.years_of_experience or '未知'} 年")
        print(f"最高学历: {resume.profile.highest_education or '未知'}")
        print(f"期望职位: {resume.profile.expected_position or '未知'}")
        print(f"期望薪资: {resume.profile.expected_salary or '未知'}")
        
        if resume.profile.skills:
            print(f"\n技能:")
            for skill in resume.profile.skills.all_skills()[:10]:
                print(f"  - {skill}")
        
        print(f"\n简历 ID: {resume.id}")
        print("使用此 ID 进行岗位匹配: python main.py match --resume-id " + resume.id)
    
    return resume


def main():
    parser = argparse.ArgumentParser(
        description="Job Search Agent - 智能求职助手",
        epilog="""
使用示例:
  # 分析简历
  python main.py resume --file /path/to/resume.pdf
  
  # 运行采集任务
  python main.py scrape --task-id 0
  
  # 登录平台 (手动登录保存状态)
  python main.py login --platform boss
  
  # 执行岗位匹配
  python main.py match --resume-id <resume_id>
  
  # 启动 Web 服务
  python main.py server
""",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    subparsers = parser.add_subparsers(dest="command", help="可用命令")
    
    # resume 命令
    resume_parser = subparsers.add_parser("resume", help="分析简历")
    resume_parser.add_argument("--file", "-f", required=True, help="简历文件路径")
    
    # scrape 命令
    scrape_parser = subparsers.add_parser("scrape", help="运行采集任务")
    scrape_parser.add_argument("--task-id", "-t", type=int, help="任务 ID")
    scrape_parser.add_argument("--keyword", "-k", help="直接指定搜索关键词")
    scrape_parser.add_argument("--platform", "-p", default="boss", help="平台 (boss/liepin/zhaopin)")
    scrape_parser.add_argument("--location", "-l", help="工作地点")
    
    # login 命令
    login_parser = subparsers.add_parser("login", help="登录平台")
    login_parser.add_argument("--platform", "-p", required=True, help="平台 (boss/liepin/zhaopin)")
    
    # browser 命令
    browser_parser = subparsers.add_parser("browser", help="打开浏览器检查状态")
    browser_parser.add_argument("--platform", "-p", required=True, help="平台 (boss/liepin/zhaopin)")
    
    # match 命令
    match_parser = subparsers.add_parser("match", help="执行岗位匹配")
    match_parser.add_argument("--resume-id", "-r", required=True, help="简历 ID")
    match_parser.add_argument("--min-score", type=int, default=50, help="最低匹配分数")
    
    # server 命令
    server_parser = subparsers.add_parser("server", help="启动 Web 服务")
    server_parser.add_argument("--host", default="0.0.0.0", help="监听地址")
    server_parser.add_argument("--port", type=int, default=8000, help="监听端口")
    
    args = parser.parse_args()
    
    if args.command == "resume":
        asyncio.run(analyze_resume(args.file))
    
    elif args.command == "scrape":
        if args.task_id is not None:
            asyncio.run(run_task(task_id=args.task_id))
        elif args.keyword:
            task_config = {
                "task_name": f"Quick Search: {args.keyword}",
                "keywords": [args.keyword],
                "platforms": [args.platform],
                "location": args.location,
                "max_pages": 2
            }
            asyncio.run(run_task(task_config=task_config))
        else:
            print("错误: 请指定 --task-id 或 --keyword")
            sys.exit(1)
    
    elif args.command == "login":
        asyncio.run(run_login(args.platform))
        
    elif args.command == "browser":
        asyncio.run(run_open_browser(args.platform))
    
    elif args.command == "match":
        asyncio.run(run_match(args.resume_id, args.min_score))
    
    elif args.command == "server":
        import uvicorn
        import logging
        # 禁用uvicorn访问日志
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
        uvicorn.run(
            "web_server:app",
            host=args.host,
            port=args.port,
            reload=True,
            log_level="warning",
            access_log=False,
        )
    
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
