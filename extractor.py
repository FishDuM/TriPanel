"""橙啦课程下载器 - 视频信息提取
使用 API 拦截 + Playwright，绕过服务端 token 验证
"""
import json
import time
from config import PLAYBACK_PAGE_URL


def extract_video_info(page, api, course_id: int, period_id: int) -> dict:
    """提取视频信息

    策略：
    1. 先用 API 获取 playInfo (roomId + token)
    2. 拦截播放页的 API 请求，注入正确的 token
    3. 加载播放页，等待 SDK 初始化
    """
    # Step 1: 获取 playInfo
    print("  获取播放信息...")
    try:
        play_info = api.get_review_play_info(course_id, period_id)
    except Exception as e:
        print(f"  获取播放信息失败: {e}")
        return _empty()

    if not play_info:
        print(f"  无播放信息")
        return _empty()

    class_info = play_info.get("classInfo", {})
    room_id = class_info.get("roomId")
    token = class_info.get("token")
    period_name = class_info.get("periodName", "")
    print(f"  roomId={room_id}, 课时={period_name}")

    if not room_id or not token:
        print(f"  缺少 roomId 或 token")
        return _empty()

    # Step 2: 设置 API 拦截，确保播放页能拿到正确的 playInfo
    url = f"{PLAYBACK_PAGE_URL}?courseId={course_id}&periodId={period_id}"

    def handle_playinfo_route(route):
        """拦截 reviewPlayInfo 请求，返回正确的数据"""
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({
                "data": play_info,
                "success": 1000,
                "msg": "",
            }),
        )

    # 拦截 reviewPlayInfo API
    page.route(f"**/reviewPlayInfo**", handle_playinfo_route)

    # Step 3: 加载播放页
    print(f"  加载播放页...")
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
    except Exception as e:
        print(f"  页面加载失败: {e}")
        page.unroute(f"**/reviewPlayInfo**")
        return _empty()

    # 取消路由拦截
    page.unroute(f"**/reviewPlayInfo**")

    # Step 4: 等待 SDK 初始化
    print("  等待百家云 SDK 初始化...")
    found = False
    for i in range(50):
        try:
            status = page.evaluate("""() => {
                const r = {hasBJY: false, hasVideo: false, hasWB: false,
                           wbCount: 0, errorText: '', loaded: false};
                try {
                    r.hasBJY = typeof BJY !== 'undefined';
                    const app = document.getElementById('app');
                    if (!app) return r;
                    function fc(n, res=[]) {
                        if (!n) return res;
                        if (n.__vue__) res.push(n.__vue__);
                        n.childNodes?.forEach(c => fc(c, res));
                        return res;
                    }
                    const comps = fc(app);
                    r.hasVideo = comps.some(c => c.$data?.videoInfo?.videos);
                    r.loaded = comps.some(c => c.$data?.loaded === true);
                    if (r.hasBJY && BJY.playback?.runtime?.whiteboardMessages) {
                        r.wbCount = BJY.playback.runtime.whiteboardMessages.length;
                        r.hasWB = r.wbCount > 0;
                    }
                    const errEl = document.querySelector('.bjy-device-detect-dialog, [class*=error]');
                    r.errorText = errEl ? errEl.innerText.substring(0, 100) : '';
                } catch(e) { r.errorText = e.message; }
                return r;
            }""")

            if i % 10 == 0:
                err = f" ERR={status['errorText']}" if status.get("errorText") else ""
                print(f"    [{i}s] V={status['hasVideo']} WB={status['hasWB']} "
                      f"wb={status['wbCount']}{err}")

            if status.get("errorText") and "token" in status["errorText"].lower():
                print(f"  仍然 token 错误: {status['errorText']}")
                # 尝试诊断：看页面 URL 是否被重定向
                current_url = page.url
                print(f"  当前 URL: {current_url}")
                break

            if status["hasVideo"]:
                print(f"  数据加载完成! ({i}s)")
                found = True
                break

        except Exception:
            pass
        time.sleep(1)

    if not found:
        # 最后尝试：直接检查 Vue 组件数据
        print("  尝试直接读取组件数据...")
        direct_check = page.evaluate("""() => {
            try {
                const app = document.getElementById('app');
                function fc(n, r=[]) {
                    if (!n) return r;
                    if (n.__vue__) r.push(n.__vue__);
                    n.childNodes?.forEach(c => fc(c, r));
                    return r;
                }
                const comps = fc(app);
                const result = [];
                comps.forEach((c, i) => {
                    const d = c.$data || {};
                    const keys = Object.keys(d);
                    if (keys.includes('videoInfo') || keys.includes('reviewPlayInfo')) {
                        result.push({
                            index: i,
                            hasVideoInfo: !!d.videoInfo?.videos,
                            hasReviewPlayInfo: !!d.reviewPlayInfo,
                            loaded: d.loaded,
                            getPlayStatus: d.getPlayStatus,
                            videoInfoKeys: d.videoInfo ? Object.keys(d.videoInfo) : [],
                        });
                    }
                });
                return result;
            } catch(e) { return [{error: e.message}]; }
        }""")
        print(f"  组件状态: {json.dumps(direct_check, ensure_ascii=False)}")

    # Step 5: 提取数据
    print("  提取数据...")

    video_info = _eval(page, """() => {
        const app = document.getElementById('app');
        if (!app) return null;
        function fc(n, r=[]) { if (!n) return r; if (n.__vue__) r.push(n.__vue__); n.childNodes?.forEach(c => fc(c, r)); return r; }
        for (const c of fc(app)) {
            if (c.$data?.videoInfo?.videos) return JSON.parse(JSON.stringify(c.$data.videoInfo));
        }
        return null;
    }""")

    wb_messages = _eval(page, """() => {
        if (typeof BJY === 'undefined') return [];
        const wm = BJY.playback?.runtime?.whiteboardMessages;
        return wm ? JSON.parse(JSON.stringify(wm)) : [];
    }""")

    playback_info_out = _eval(page, """() => {
        const app = document.getElementById('app');
        if (!app) return null;
        function fc(n, r=[]) { if (!n) return r; if (n.__vue__) r.push(n.__vue__); n.childNodes?.forEach(c => fc(c, r)); return r; }
        for (const c of fc(app)) {
            if (c.$data?.reviewPlayInfo) return JSON.parse(JSON.stringify(c.$data.reviewPlayInfo));
        }
        return null;
    }""")

    docs = _eval(page, """() => {
        if (typeof BJY === 'undefined') return {};
        const d = BJY.playback?.runtime?.docs;
        return d ? JSON.parse(JSON.stringify(d)) : {};
    }""")

    result = {
        "videoInfo": video_info or {},
        "whiteboardMessages": wb_messages or [],
        "playbackInfo": playback_info_out or {},
        "docs": docs or {},
    }

    _print_stats(result)
    return result


def _eval(page, js, retries=3):
    for i in range(retries):
        try:
            r = page.evaluate(js)
            if r: return r
        except Exception:
            pass
        time.sleep(0.5)
    return None


def _empty():
    return {"videoInfo": {}, "whiteboardMessages": [], "playbackInfo": {}, "docs": {}}


def _print_stats(result):
    vi = result["videoInfo"]
    wm = result["whiteboardMessages"]
    print(f"\n  提取结果:")
    if vi.get("videos", {}).get("superHD"):
        v = vi["videos"]["superHD"][0]
        print(f"    视频: {v.get('width')}x{v.get('height')}, "
              f"{v.get('duration', 0)}秒, {v.get('size', 0)/1024/1024:.1f}MB")
    if vi.get("audio"):
        print(f"    音频: 有")
    if vi.get("pages"):
        print(f"    PPT页面: {len(vi['pages'])} 个")
    print(f"    白板消息: {len(wm)} 条")
    if wm:
        types = {}
        for m in wm:
            t = m.get("message_type", "?")
            types[t] = types.get(t, 0) + 1
        for t, c in types.items():
            print(f"      {t}: {c}")
