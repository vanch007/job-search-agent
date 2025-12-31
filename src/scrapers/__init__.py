"""
采集器模块
"""

from .base import BaseScraper
from .boss import BossScraper
from .liepin import LiepinScraper
from .zhaopin import ZhaopinScraper


def get_scraper(platform: str) -> BaseScraper:
    """获取采集器实例"""
    scrapers = {
        "boss": BossScraper,
        "liepin": LiepinScraper,
        "zhaopin": ZhaopinScraper,
    }
    
    if platform not in scrapers:
        raise ValueError(f"Unknown platform: {platform}. Available: {list(scrapers.keys())}")
    
    return scrapers[platform]()


__all__ = ["BaseScraper", "BossScraper", "LiepinScraper", "ZhaopinScraper", "get_scraper"]
