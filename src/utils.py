"""
通用工具函数
"""

import asyncio
import json
import random
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


async def random_sleep(min_seconds: float, max_seconds: float):
    """随机延迟，模拟人类行为"""
    delay = random.uniform(min_seconds, max_seconds)
    await asyncio.sleep(delay)


def log_time(message: str):
    """带时间戳的日志输出"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}", flush=True)


def get_hash(text: str) -> str:
    """生成文本的 MD5 哈希"""
    return hashlib.md5(text.encode()).hexdigest()


def save_to_jsonl(data: dict, file_path: Path):
    """追加保存数据到 JSONL 文件"""
    with open(file_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False) + "\n")


def write_jsonl(data_list: list, file_path: Path):
    """覆盖写入整个列表到 JSONL 文件"""
    with open(file_path, "w", encoding="utf-8") as f:
        for item in data_list:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")


def load_from_jsonl(file_path: Path) -> list:
    """从 JSONL 文件读取所有数据"""
    if not file_path.exists():
        return []
    
    data = []
    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            try:
                data.append(json.loads(line.strip()))
            except json.JSONDecodeError:
                continue
    return data


def safe_get(data: dict, *keys, default: Any = None) -> Any:
    """安全获取嵌套字典的值"""
    for key in keys:
        if isinstance(data, dict):
            data = data.get(key, default)
        else:
            return default
    return data


def format_salary(salary_min: Optional[int], salary_max: Optional[int]) -> str:
    """格式化薪资范围"""
    if salary_min and salary_max:
        return f"{salary_min//1000}K-{salary_max//1000}K"
    elif salary_min:
        return f"{salary_min//1000}K以上"
    elif salary_max:
        return f"{salary_max//1000}K以下"
    return "面议"


def parse_salary_text(salary_text: str) -> tuple:
    """解析薪资文本，返回 (min, max)"""
    import re
    
    # 处理常见格式: "15K-25K", "15-25K", "15000-25000"
    patterns = [
        r"(\d+)[kK]-(\d+)[kK]",  # 15K-25K
        r"(\d+)-(\d+)[kK]",  # 15-25K
        r"(\d+)-(\d+)",  # 15000-25000
    ]
    
    for pattern in patterns:
        match = re.search(pattern, salary_text)
        if match:
            min_val, max_val = int(match.group(1)), int(match.group(2))
            # 如果是 K 格式，乘以 1000
            if "k" in salary_text.lower() or max_val < 1000:
                min_val *= 1000
                max_val *= 1000
            return min_val, max_val
    
    return None, None
