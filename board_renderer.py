"""橙啦课程下载器 - 板书视频渲染器
将百家云白板标注事件流 + PPT页面 合成为板书视频 (_板书.mp4)
"""
import bisect
import io
import json
import os
import shutil
import subprocess
import sys
from PIL import Image, ImageDraw, ImageFont
from config import FFMPEG_PATH

# 百家云 encodeType=2 解码：base64 变种，4字符 = (x_12bit, y_12bit)，scale=4095
_B64_MAP = {c: i for i, c in enumerate(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/")}


def _decode_doodle_points(points_str):
    """解码百家云 encodeType=2 编码的坐标点"""
    coords = []
    for i in range(0, len(points_str) - 3, 4):
        v0 = _B64_MAP.get(points_str[i])
        v1 = _B64_MAP.get(points_str[i + 1])
        v2 = _B64_MAP.get(points_str[i + 2])
        v3 = _B64_MAP.get(points_str[i + 3])
        if v0 is None or v1 is None or v2 is None or v3 is None:
            continue
        bits = (v0 << 18) | (v1 << 12) | (v2 << 6) | v3
        x = ((bits >> 12) & 0xFFF) / 4095.0
        y = (bits & 0xFFF) / 4095.0
        coords.append((x, y))
    return coords


def _try_remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


class BoardRenderer:
    """板书视频渲染器"""

    def __init__(self, ppt_images: dict, whiteboard_messages: list,
                 output_width: int = 1920, output_height: int = 1080, fps: int = 3):
        self.ppt_images = ppt_images
        self.messages = sorted(whiteboard_messages, key=lambda m: m.get("offset_timestamp", 0))
        self.width = output_width
        self.height = output_height
        self.fps = fps

        # 预加载 PPT 图片并缩放
        self._ppt_cache = {}
        for page, path in ppt_images.items():
            if os.path.exists(path):
                img = Image.open(path).convert("RGB")
                img = img.resize((self.width, self.height), Image.LANCZOS)
                self._ppt_cache[page] = img

        self._blank_bg = Image.new("RGB", (self.width, self.height), "white")

        # 字体缓存（避免每帧每形状都从磁盘加载字体）
        self._font_cache = {}

        # 解析消息（含预解析坐标点）
        self._parse_messages()

        # 构建时间戳索引，用于二分查找
        self._timeline_ts = [ts for ts, _, _ in self.timeline]

    def _parse_messages(self):
        """解析白板消息，建立时间轴，预解析坐标点"""
        self.timeline = []  # [(timestamp_ms, current_page, shapes_until_now)]

        current_page = 0
        shapes = []

        for msg in self.messages:
            mt = msg.get("message_type")
            ts = msg.get("offset_timestamp", 0)
            page = msg.get("page", current_page)

            if mt == "page_change":
                current_page = page
                self.timeline.append((ts, current_page, list(shapes)))

            elif mt in ("shape_add", "shape_append"):
                shape = msg.get("shape", {})
                shape["_page"] = page
                shape["_ts"] = ts
                # 预解析坐标点，避免每帧重复 JSON 解析
                self._pre_parse_points(shape)
                shapes.append(shape)
                self.timeline.append((ts, current_page, list(shapes)))

            elif mt == "shape_update":
                shape_list = msg.get("shape_list", [])
                for s in shape_list:
                    number = s.get("number", "")
                    updated = False
                    for i, existing in enumerate(shapes):
                        if existing.get("number") == number:
                            shapes[i].update(s)
                            shapes[i]["_page"] = page
                            self._pre_parse_points(shapes[i])
                            updated = True
                            break
                    if not updated:
                        s["_page"] = page
                        s["_ts"] = ts
                        self._pre_parse_points(s)
                        shapes.append(s)
                self.timeline.append((ts, current_page, list(shapes)))

            elif mt == "shape_del":
                del_list = msg.get("shape_list", [])
                del_numbers = set()
                for s in del_list:
                    if s.get("number"):
                        del_numbers.add(s["number"])
                if del_numbers:
                    shapes = [s for s in shapes if s.get("number") not in del_numbers]
                else:
                    del_names = msg.get("shape_name", [])
                    if del_names:
                        shapes = [s for s in shapes if s.get("name") not in del_names]

    def _pre_parse_points(self, shape: dict):
        """预解析形状的坐标点，缓存到 _parsed_points"""
        points_str = shape.get("points", "")
        if not points_str:
            shape["_parsed_points"] = []
            return
        try:
            encode_type = shape.get("encodeType", 0)
            if encode_type == 2:
                # 百家云 base64 编码: 4字符 = (x_12bit, y_12bit), scale=4095
                coords = _decode_doodle_points(points_str)
                shape["_parsed_points"] = [
                    (x * self.width, y * self.height) for x, y in coords
                ]
            else:
                # 旧版 JSON 格式
                points = json.loads(points_str)
                shape["_parsed_points"] = [
                    (float(p.get("x", 0)) * self.width, float(p.get("y", 0)) * self.height)
                    for p in points
                ]
        except (json.JSONDecodeError, TypeError, ValueError):
            shape["_parsed_points"] = []

    def _get_font(self, font_size: int) -> ImageFont.FreeTypeFont:
        """获取缓存的字体"""
        if font_size not in self._font_cache:
            try:
                self._font_cache[font_size] = ImageFont.truetype("msyh.ttc", font_size)
            except (OSError, IOError):
                try:
                    self._font_cache[font_size] = ImageFont.truetype("simhei.ttf", font_size)
                except (OSError, IOError):
                    self._font_cache[font_size] = ImageFont.load_default()
        return self._font_cache[font_size]

    def _draw_shape(self, draw: ImageDraw.Draw, shape: dict, current_page: int):
        """在画布上绘制一个形状"""
        if shape.get("_page", current_page) != current_page:
            return

        name = shape.get("name", "")
        line_width = max(1, int(float(shape.get("lineWidth", 2)) * self.width / 500))

        if name == "Text":
            color = shape.get("fillStyle", "#000000")
            x = float(shape.get("x", 0)) * self.width
            y = float(shape.get("y", 0)) * self.height
            text = shape.get("text", "")
            if not text:
                return
            font_size = max(12, int(float(shape.get("fontSize", "0.02")) * self.height))
            font = self._get_font(font_size)
            draw.text((x, y), text, fill=color, font=font)
        elif name == "Doodle":
            # 画笔颜色用 strokeStyle，不是 fillStyle
            color = shape.get("strokeStyle", shape.get("fillStyle", "#000000"))
            alpha = shape.get("strokeAlpha", 1)
            points = shape.get("_parsed_points", [])
            if not points:
                return
            if len(points) == 1:
                x, y = points[0]
                r = line_width // 2 + 1
                draw.ellipse([x - r, y - r, x + r, y + r], fill=color)
            else:
                draw.line(points, fill=color, width=line_width)
        else:
            # 其他形状类型（兜底）
            color = shape.get("strokeStyle", shape.get("fillStyle", "#000000"))
            points = shape.get("_parsed_points", [])
            if not points:
                return
            if len(points) == 1:
                x, y = points[0]
                r = line_width // 2 + 1
                draw.ellipse([x - r, y - r, x + r, y + r], fill=color)
            else:
                draw.line(points, fill=color, width=line_width)

    def _find_state(self, timestamp_ms: int):
        """二分查找时间戳对应的页面和形状"""
        idx = bisect.bisect_right(self._timeline_ts, timestamp_ms) - 1
        if idx < 0:
            return 0, []
        return self.timeline[idx][1], self.timeline[idx][2]

    def render_video(self, output_path: str, duration_sec: int,
                     progress_callback=None) -> bool:
        """渲染完整板书视频

        Args:
            output_path: 输出 MP4 路径
            duration_sec: 视频时长（秒）
            progress_callback: 进度回调

        Returns:
            是否成功
        """
        if os.path.exists(output_path):
            size = os.path.getsize(output_path)
            print(f"  ⏭️  已存在 ({size / 1024 / 1024:.1f}MB): {os.path.basename(output_path)}")
            return True

        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        frame_interval = 1000 / self.fps
        total_frames = int(duration_sec * self.fps)
        print(f"  渲染板书视频: {total_frames} 帧, {self.fps}fps, {duration_sec}秒")

        # 预渲染各页干净背景（不复制，原地使用）
        bg_cache = {}
        for pg, cached_img in self._ppt_cache.items():
            bg_cache[pg] = cached_img
        blank = self._blank_bg

        proc = None
        stderr_fh = None
        stderr_file = output_path + ".ffmpeg.log"
        try:
            ffmpeg_cmd = [
                FFMPEG_PATH, "-y",
                "-f", "image2pipe",
                "-framerate", str(self.fps),
                "-i", "-",
                "-c:v", "libx264",
                "-preset", "fast",
                "-crf", "28",
                "-tune", "fastdecode",
                "-pix_fmt", "yuv420p",
                "-r", str(self.fps),
                output_path,
            ]
            stderr_fh = open(stderr_file, "w", encoding="utf-8", errors="replace")
            proc = subprocess.Popen(
                ffmpeg_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=stderr_fh,
            )

            # 帧缓存：相邻帧如果 timeline 状态相同，直接复用 JPEG 字节
            last_state = None   # (page, id(shapes_list))
            last_jpeg = None    # 上一帧的 JPEG 字节
            cached_count = 0

            for i in range(total_frames):
                ts_ms = int(i * frame_interval)
                page, shapes = self._find_state(ts_ms)
                state = (page, id(shapes))

                if state == last_state and last_jpeg is not None:
                    # 状态未变，直接写入缓存的 JPEG
                    proc.stdin.write(last_jpeg)
                    cached_count += 1
                else:
                    # 状态变化，重新渲染
                    bg = bg_cache.get(page, blank)
                    frame = bg.copy()
                    draw = ImageDraw.Draw(frame)
                    for shape in shapes:
                        self._draw_shape(draw, shape, page)
                    buf = io.BytesIO()
                    frame.save(buf, format="JPEG", quality=75, optimize=False,
                               progressive=False)
                    last_jpeg = buf.getvalue()
                    proc.stdin.write(last_jpeg)
                    last_state = state

                if i % self.fps == 0 or i == total_frames - 1:
                    pct = (i + 1) / total_frames * 100
                    done = (i + 1) // self.fps
                    bar_len = 30
                    filled = int(bar_len * pct / 100)
                    bar = "█" * filled + "░" * (bar_len - filled)
                    sys.stdout.write(f"\r  [{bar}] {pct:5.1f}%  {done}/{duration_sec}s "
                                     f"缓存{cached_count}")
                    sys.stdout.flush()

            proc.stdin.close()
            proc.wait()
            stderr_fh.close()
            print()

            if proc.returncode != 0:
                with open(stderr_file, "r", encoding="utf-8", errors="replace") as f:
                    err = f.read(500)
                print(f"  ❌ 合成失败: {err}")
                return False

            _try_remove(stderr_file)
            temp_dir = output_path + "_frames"
            if os.path.isdir(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)

        except Exception as e:
            print(f"  ❌ 合成失败: {e}")
            if proc:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
                proc.kill()
            if stderr_fh and not stderr_fh.closed:
                stderr_fh.close()
            return False

        size = os.path.getsize(output_path)
        print(f"  ✅ 板书视频完成: {os.path.basename(output_path)} ({size / 1024 / 1024:.1f}MB)")
        return True


if __name__ == "__main__":
    import json

    debug_file = "video_info_debug.json"
    if not os.path.exists(debug_file):
        print("❌ 请先运行 extractor.py 生成调试数据")
        exit(1)

    with open(debug_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    vi = data["videoInfo"]
    wm = data["whiteboardMessages"]

    pages = vi.get("pages", [])
    if pages:
        doc = pages[0].get("doc", {})
        url_prefix = doc.get("urlPrefix", "")
        total = doc.get("totalPages", 1)

        from downloader import download_ppt_images
        img_dir = os.path.join("test_output", "ppt_pages")
        img_paths = download_ppt_images(url_prefix, total, img_dir)
        ppt_images = {i: p for i, p in enumerate(img_paths)}
    else:
        print("❌ 无 PPT 页面数据")
        exit(1)

    renderer = BoardRenderer(ppt_images, wm, fps=2)
    duration = int(vi.get("videos", {}).get("superHD", [{}])[0].get("duration", 60))
    renderer.render_video(
        os.path.join("test_output", "board_test.mp4"),
        duration_sec=min(duration, 60),
    )
