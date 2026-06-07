"""橙啦课程下载器 - 登录模块
使用 Playwright 浏览器登录橙啦，确保登录态有效
"""
import json
import os
from config import COOKIE_FILE


def create_browser_session(headless: bool = False):
    """创建 Playwright 浏览器会话（不加载旧 Cookie）"""
    from playwright.sync_api import sync_playwright

    p = sync_playwright().start()
    browser = p.chromium.launch(headless=headless)
    context = browser.new_context(
        viewport={"width": 1920, "height": 1080},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    )
    page = context.new_page()
    return p, browser, context, page


def login_interactive(page, context) -> dict:
    """交互式登录：让用户在浏览器中登录，验证成功后保存 Cookie

    Args:
        page: Playwright page
        context: Playwright context

    Returns:
        Cookie 字典
    """
    print("\n" + "=" * 50)
    print("  需要登录橙啦账号")
    print("=" * 50)

    # 打开登录页
    page.goto("https://u.orangevip.com/pc/login", wait_until="domcontentloaded", timeout=30000)
    print("\n浏览器已打开橙啦登录页面")
    print("请在浏览器中完成登录（扫码或账号密码）")
    print("登录成功后（看到课程页面），回到这里按回车...\n")
    input()

    # 等待页面稳定
    page.wait_for_timeout(2000)

    # 验证登录：尝试调用课程列表 API
    print("验证登录状态...")
    try:
        resp = page.evaluate("""async () => {
            try {
                const r = await fetch('https://clapp.orangevip.com/otm/web/course/list', {
                    method: 'POST',
                    credentials: 'include',
                });
                const data = await r.json();
                return {ok: data.success === 1000, count: data.courseList?.length || 0, msg: data.msg};
            } catch(e) {
                return {ok: false, error: e.message};
            }
        }""")

        if resp.get("ok"):
            print(f"  登录成功! 找到 {resp['count']} 个课程")
        else:
            print(f"  登录验证失败: {resp}")
            print("  请确保已在浏览器中登录，然后重新运行程序")
            return {}
    except Exception as e:
        print(f"  验证出错: {e}")
        return {}

    # 保存 Cookie
    cookies_list = context.cookies()
    cookies = {}
    for c in cookies_list:
        cookies[c["name"]] = c["value"]

    with open(COOKIE_FILE, "w", encoding="utf-8") as f:
        json.dump(cookies, f, ensure_ascii=False, indent=2)
    print(f"  已保存 {len(cookies)} 个 Cookie")

    return cookies


def has_valid_cookies(page) -> bool:
    """检查浏览器是否有有效的橙啦 Cookie

    通过在浏览器内调用 API 来验证
    """
    try:
        result = page.evaluate("""async () => {
            try {
                const r = await fetch('https://clapp.orangevip.com/otm/web/course/list', {
                    method: 'POST',
                    credentials: 'include',
                });
                const data = await r.json();
                return data.success === 1000 && data.courseList?.length > 0;
            } catch(e) {
                return false;
            }
        }""")
        return result
    except Exception:
        return False


def load_cookies() -> dict:
    """从文件加载 Cookie"""
    if not os.path.exists(COOKIE_FILE):
        return {}
    with open(COOKIE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)
