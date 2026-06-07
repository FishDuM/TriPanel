"""橙啦课程下载器 - 配置文件"""
import os

# === 目录配置 ===
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(BASE_DIR, "cookies.json")
DOWNLOAD_DIR = os.path.join(BASE_DIR, "Download")
FFMPEG_PATH = os.path.join(os.path.dirname(BASE_DIR), "Source", "ffmpeg.exe")

# === 橙啦 API 地址 ===
API_BASE = "https://clapp.orangevip.com"
COURSE_LIST_URL = f"{API_BASE}/otm/web/course/list"
COURSE_DETAIL_URL = f"{API_BASE}/otm/web/course/query/coursePeriod"
PERIOD_LIST_URL = f"{API_BASE}/otm/web/course/query/periodList"
REVIEW_PLAY_INFO_URL = f"{API_BASE}/otm/web/course/v2/reviewPlayInfo"

# === 播放页地址 ===
PLAYBACK_PAGE_URL = "https://www.orangevip.com/playcheckbjy/playback"

# === 默认请求头 ===
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Origin": "https://www.orangevip.com",
    "Referer": "https://www.orangevip.com/",
}
