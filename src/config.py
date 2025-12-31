"""
Job Search Agent - 智能求职助手
配置管理模块
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()

# 项目根目录
PROJECT_ROOT = Path(__file__).parent.parent

# 数据目录
DATA_DIR = PROJECT_ROOT / "data"
RESUMES_DIR = DATA_DIR / "resumes"
JOBS_DIR = DATA_DIR / "jobs"
MATCHES_DIR = DATA_DIR / "matches"
STATES_DIR = DATA_DIR / "states"

# 统一数据库路径
DATABASE_PATH = DATA_DIR / "jobsearch.db"

# 确保目录存在
for dir_path in [RESUMES_DIR, JOBS_DIR, MATCHES_DIR, STATES_DIR]:
    dir_path.mkdir(parents=True, exist_ok=True)

# LLM 配置
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "vertex_ai")  # vertex_ai 或 openai
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
GOOGLE_CLOUD_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")

# Vertex AI 模型配置
# Pro 模型：简历解析、匹配评分、优化建议
VERTEX_AI_MODEL = os.getenv("VERTEX_AI_MODEL", "gemini-2.0-flash-exp")
# Flash 模型：快速筛选、去重（更便宜）
VERTEX_AI_MODEL_FLASH = os.getenv("VERTEX_AI_MODEL_FLASH", "gemini-2.5-flash-preview-05-20")
VERTEX_AI_LOCATION = os.getenv("VERTEX_AI_LOCATION", "us-central1")

# Web 认证
WEB_USERNAME = os.getenv("WEB_USERNAME", "admin")
WEB_PASSWORD = os.getenv("WEB_PASSWORD", "admin123")

# 运行配置
RUN_HEADLESS = os.getenv("RUN_HEADLESS", "true").lower() == "true"
DEBUG_MODE = os.getenv("DEBUG_MODE", "false").lower() == "true"

# 配置文件
CONFIG_FILE = PROJECT_ROOT / "config.json"

# 平台状态文件
PLATFORM_STATES = {
    "boss": STATES_DIR / "boss_state.json",
    "liepin": STATES_DIR / "liepin_state.json",
    "zhaopin": STATES_DIR / "zhaopin_state.json",
}

# 平台 URL
PLATFORM_URLS = {
    "boss": "https://www.zhipin.com",
    "liepin": "https://www.liepin.com",
    "zhaopin": "https://www.zhaopin.com",
}

# AI Prompts 目录
PROMPTS_DIR = Path(__file__).parent / "llm" / "prompts"
