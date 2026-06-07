"""橙啦课程下载器 - 后处理
目录组织 + PotPlayer 播放列表生成
"""
import os


def organize_directory(base_dir: str, course_name: str) -> dict:
    """创建标准目录结构

    Args:
        base_dir: 下载根目录
        course_name: 课程名称

    Returns:
        目录路径字典
    """
    course_dir = os.path.join(base_dir, course_name)
    dirs = {
        "courseware": os.path.join(course_dir, "{0}--课件"),
        "lessons": os.path.join(course_dir, "{1}--课程"),
        "materials": os.path.join(course_dir, "{2}--资料"),
    }
    for d in dirs.values():
        os.makedirs(d, exist_ok=True)
    return dirs


def generate_dpl(course_dir: str, videos: list):
    """生成 PotPlayer 播放列表 (.dpl)

    Args:
        course_dir: 课程目录
        videos: [{"path": "相对路径", "title": "标题"}, ...]
    """
    lines = ["DAUMPLAYLIST"]
    for i, v in enumerate(videos, 1):
        rel_path = os.path.relpath(v["path"], course_dir)
        rel_path = rel_path.replace("\\", "/")
        lines.append(f"{i}*file*{rel_path}")
        lines.append(f"{i}*title*{v['title']}")

    dpl_path = os.path.join(course_dir, "播放列表.dpl")
    with open(dpl_path, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(lines))

    # 生成修复脚本
    bat_path = os.path.join(course_dir, "修复播放列表.bat")
    with open(bat_path, "w", encoding="gbk") as f:
        f.write('@echo off\n')
        f.write('chcp 936\n')
        f.write('copy .dpl.bak_lel 播放列表.dpl\n')
        f.write('echo 成功修复播放列表.dpl\n')
        f.write('echo 请用Potplayer打开播放列表.dpl观看课程视频。\n')
        f.write('pause\n')

    # 备份
    bak_path = os.path.join(course_dir, ".dpl.bak_lel")
    with open(bak_path, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(lines))

    print(f"  📋 播放列表已生成: {dpl_path}")
