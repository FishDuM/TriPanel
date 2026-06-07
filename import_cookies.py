"""快速 Cookie 导入工具
在浏览器控制台(F12→Console)运行以下代码，然后把输出粘贴到这里
"""
import json
import os
from config import COOKIE_FILE

# === 在浏览器 Console 中运行这段代码获取 Cookie ===
BROWSER_JS = r"""
// 复制以下输出
JSON.stringify(document.cookie.split(';').reduce((acc, c) => {
    const [k, ...v] = c.trim().split('=');
    acc[k] = v.join('=');
    return acc;
}, {}))
"""

print("=" * 50)
print("请在浏览器中操作:")
print("1. 打开 https://www.orangevip.com (确保已登录)")
print("2. 按 F12 → Console")
print("3. 粘贴运行以下代码:")
print()
print(BROWSER_JS)
print()
print("4. 复制输出的 JSON 字符串")
print("=" * 50)

cookie_str = input("\n请粘贴 Cookie JSON 字符串: ").strip()

try:
    cookies = json.loads(cookie_str)
    with open(COOKIE_FILE, "w", encoding="utf-8") as f:
        json.dump(cookies, f, ensure_ascii=False, indent=2)
    print(f"\n已保存 {len(cookies)} 个 Cookie 到 {COOKIE_FILE}")
    for k in cookies:
        print(f"  {k}")
except json.JSONDecodeError as e:
    print(f"\nJSON 解析失败: {e}")
    print("请确保复制的是完整的 JSON 字符串")
