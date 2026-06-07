"""橙啦课程下载器 - 文件下载器
负责下载视频、音频、PPT页面图片
"""
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from config import FFMPEG_PATH

_print_lock = threading.Lock()


def _try_remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def download_file(url: str, save_path: str, desc: str = "") -> bool:
    """下载单个文件

    Args:
        url: 下载地址
        save_path: 保存路径
        desc: 描述信息（用于日志）

    Returns:
        是否成功
    """
    if os.path.exists(save_path):
        size = os.path.getsize(save_path)
        print(f"  ⏭️  已存在 ({size / 1024 / 1024:.1f}MB): {desc or os.path.basename(save_path)}")
        return True

    os.makedirs(os.path.dirname(save_path), exist_ok=True)

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://www.orangevip.com/",
        "Origin": "https://www.orangevip.com",
    }

    print(f"  ⬇️  开始下载: {desc or os.path.basename(save_path)}")
    max_retries = 3
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, headers=headers, stream=True, timeout=120)
            resp.raise_for_status()

            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0

            with open(save_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):  # 1MB chunks
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        pct = downloaded / total * 100
                        with _print_lock:
                            sys.stdout.write(
                                f"\r  📥 {downloaded / 1024 / 1024:.1f}/"
                                f"{total / 1024 / 1024:.1f}MB ({pct:.1f}%)")
                            sys.stdout.flush()

            with _print_lock:
                sys.stdout.write("\n")
                print(f"  ✅ 下载完成: {os.path.basename(save_path)}")
            return True

        except Exception as e:
            if attempt < max_retries - 1:
                wait = 2 ** attempt
                with _print_lock:
                    sys.stdout.write("\n")
                    print(f"  ⚠️  下载失败 (第{attempt+1}次), {wait}秒后重试: {e}")
                time.sleep(wait)
            else:
                with _print_lock:
                    sys.stdout.write("\n")
                    print(f"  ❌ 下载失败 (已重试{max_retries}次): {e}")
                if os.path.exists(save_path):
                    os.remove(save_path)
                return False


def download_ev1_to_mp4(ev1_url: str, save_path: str, desc: str = "") -> bool:
    """下载 .ev1 视频并转换为 MP4

    Args:
        ev1_url: 百家云 .ev1 视频地址
        save_path: 最终 MP4 保存路径
        desc: 描述

    Returns:
        是否成功
    """
    if os.path.exists(save_path):
        size = os.path.getsize(save_path)
        print(f"  ⏭️  已存在 ({size / 1024 / 1024:.1f}MB): {desc or os.path.basename(save_path)}")
        return True

    # 先下载为临时文件（不用 .flv 后缀，避免误导 ffmpeg 格式检测）
    temp_file = save_path + ".tmp"

    # 补全协议
    if ev1_url.startswith("//"):
        ev1_url = "https:" + ev1_url

    if not download_file(ev1_url, temp_file, desc):
        return False

    # 诊断：检查文件头
    with open(temp_file, "rb") as f:
        header = f.read(12)
    magic = header[:4]
    if magic == b'FLV\x00':
        fmt_hint = "FLV"
    elif magic[4:8] == b'ftyp':
        fmt_hint = "MP4/MOV"
    elif header[0:1] == b'\x47':
        fmt_hint = "MPEG-TS"
    else:
        fmt_hint = f"unknown (hex: {header[:8].hex()})"
    print(f"  文件格式: {fmt_hint}")

    # ffmpeg 转换 → .mp4
    print(f"  🔄 转换为 MP4...")
    try:
        for attempt, cmd in enumerate([
            # 1) 流复制，自动检测格式
            [FFMPEG_PATH, "-y", "-i", temp_file, "-c", "copy", save_path],
            # 2) 流复制，强制 FLV 输入
            [FFMPEG_PATH, "-y", "-f", "flv", "-i", temp_file, "-c", "copy", save_path],
            # 3) 重编码，自动检测格式
            [FFMPEG_PATH, "-y", "-i", temp_file,
             "-c:v", "libx264", "-preset", "fast", "-crf", "23",
             "-c:a", "aac", save_path],
        ]):
            result = subprocess.run(cmd, capture_output=True, timeout=3600,
                                    encoding="utf-8", errors="replace")
            if result.returncode == 0:
                _try_remove(temp_file)
                size = os.path.getsize(save_path)
                print(f"  ✅ 转换完成: {os.path.basename(save_path)} ({size / 1024 / 1024:.1f}MB)")
                return True
            if attempt == 0:
                print(f"  ⚠️  流复制失败，尝试其他方式...")

        # 全部失败
        err_lines = result.stderr.strip().splitlines()
        err_msg = "\n".join(err_lines[-5:]) if err_lines else result.stderr
        print(f"  ❌ 转换失败:\n{err_msg}")
        _try_remove(temp_file)
        return False

    except Exception as e:
        print(f"  ❌ 转换失败: {e}")
        _try_remove(temp_file)
        return False


def download_ppt_images(url_prefix: str, total_pages: int, save_dir: str,
                        max_workers: int = 5) -> list:
    """下载 PPT 页面图片（并发下载）

    百家云图片 URL 格式: {urlPrefix}_{page从1开始}.png
    例如: https://img.baijiayun.com/142359350_z7fl9a22_1.png

    Args:
        url_prefix: 图片 URL 前缀
        total_pages: 总页数
        save_dir: 保存目录
        max_workers: 并发下载线程数

    Returns:
        已下载图片的路径列表
    """
    os.makedirs(save_dir, exist_ok=True)
    paths = [None] * total_pages

    def _download_one(page_idx):
        page = page_idx  # 0-based
        # 百家云格式: {urlPrefix}_{page+1}.png (1-based, PNG)
        img_url = f"{url_prefix}_{page + 1}.png"
        img_path = os.path.join(save_dir, f"{page}.png")

        if os.path.exists(img_path):
            return (page, img_path)

        for url in [img_url, f"{url_prefix}/{page}.jpg"]:
            try:
                resp = requests.get(url, timeout=30)
                resp.raise_for_status()
                with open(img_path, "wb") as f:
                    f.write(resp.content)
                return (page, img_path)
            except Exception:
                continue
        print(f"  PPT第{page+1}页下载失败")
        return (page, None)

    if total_pages > 0:
        with ThreadPoolExecutor(max_workers=min(max_workers, total_pages)) as pool:
            for page_idx, img_path in pool.map(_download_one, range(total_pages)):
                paths[page_idx] = img_path

    result = [p for p in paths if p is not None]
    print(f"  PPT图片: {len(result)}/{total_pages} 页")
    return result


def merge_video_audio(video_path: str, audio_source: str, output_path: str) -> bool:
    """合并板书视频 + 音频 → 完整视频

    Args:
        video_path: 板书视频路径 (无声 MP4)
        audio_source: 音频文件路径或 URL
        output_path: 输出路径

    Returns:
        是否成功
    """
    if os.path.exists(output_path):
        size = os.path.getsize(output_path)
        print(f"  已存在 ({size/1024/1024:.1f}MB): {os.path.basename(output_path)}")
        return True

    # 判断是文件路径还是 URL
    if os.path.exists(audio_source):
        audio_path = audio_source
    else:
        # 是 URL，先下载
        if audio_source.startswith("//"):
            audio_source = "https:" + audio_source
        audio_path = output_path + ".tmp.mp3"
        print(f"  下载音频用于合并...")
        try:
            resp = requests.get(audio_source, stream=True, timeout=120,
                                headers={"Referer": "https://www.orangevip.com/"})
            resp.raise_for_status()
            with open(audio_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    f.write(chunk)
        except Exception as e:
            print(f"  音频下载失败: {e}")
            return False

    cmd = [
        FFMPEG_PATH, "-y",
        "-i", video_path,
        "-i", audio_path,
        "-c:v", "copy",
        "-c:a", "copy",
        "-shortest",
        output_path,
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, timeout=3600,
                                encoding="utf-8", errors="replace")
        if result.returncode != 0:
            print(f"  合并失败: {result.stderr[:200]}")
            return False
    except Exception as e:
        print(f"  合并失败: {e}")
        return False

    # 清理临时音频（仅当是下载的临时文件时）
    if audio_path != audio_source:
        try:
            os.remove(audio_path)
        except Exception:
            pass

    size = os.path.getsize(output_path)
    print(f"  合并完成: {os.path.basename(output_path)} ({size/1024/1024:.1f}MB)")
    return True
