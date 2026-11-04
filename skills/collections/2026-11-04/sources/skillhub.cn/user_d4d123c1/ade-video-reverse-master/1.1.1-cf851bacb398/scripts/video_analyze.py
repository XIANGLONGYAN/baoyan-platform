#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阿德视频反推大师 - 视频预处理工具
基于 ffmpeg（必需）与 yt-dlp（可选），零额外 Python 依赖（仅标准库）。

功能（子命令为位置参数，非 -- 开关）：
  info             提取视频元信息（时长/分辨率/帧率/编码/音轨）
  detect-shots     镜头切分（ffmpeg scene 检测），输出 shots.json
  extract-frames   按镜头边界抽帧（每镜头 1-2 张代表帧）
  extract-audio    分离音轨
  download         通过 yt-dlp 下载视频链接（抖音/B站/YouTube 等）

用法示例：
  python video_analyze.py info video.mp4
  python video_analyze.py detect-shots video.mp4 --threshold 0.3 --out shots.json
  python video_analyze.py extract-frames video.mp4 --shots shots.json --out-dir frames
  python video_analyze.py extract-audio video.mp4 --out-dir audio
  python video_analyze.py download "https://www.bilibili.com/video/BVxxxx" --out-dir downloads
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def find_tool(name: str) -> str:
    """在 PATH 中查找可执行文件，返回完整路径或空字符串。
    优先读取同名大写环境变量（FFMPEG/FFPROBE/YTDLP 或 FFMPEG_PATH 等）指定的完整路径。"""
    env_keys = [name.upper(), name.upper().replace("-", ""), f"{name.upper()}_PATH"]
    for key in env_keys:
        val = os.environ.get(key, "").strip()
        if val and os.path.isfile(val):
            return val
    path = shutil.which(name)
    if path:
        return path
    # Windows 常见安装位置补充探测
    candidates = [
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links"),
        os.path.expandvars(r"%USERPROFILE%\scoop\shims"),
        r"C:\ffmpeg\bin",
        r"C:\Program Files\ffmpeg\bin",
        # npm 包 ffmpeg-static 默认安装位置（WorkBuddy 受管 Node workspace）
        os.path.expanduser(r"~\.workbuddy\binaries\node\workspace\node_modules\ffmpeg-static"),
    ]
    for cand in candidates:
        exe = os.path.join(cand, name + (".exe" if os.name == "nt" else ""))
        if os.path.isfile(exe):
            return exe
    return ""


FFMPEG = find_tool("ffmpeg")
FFPROBE = find_tool("ffprobe")
YTDLP = find_tool("yt-dlp")


def run(cmd: list, capture: bool = True) -> subprocess.CompletedProcess:
    """执行外部命令，stdout/stderr 按 UTF-8 解码。"""
    kwargs = {}
    if capture:
        kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    proc = subprocess.run(cmd, **kwargs)
    return proc


def parse_duration_text(text: str) -> float:
    """解析 ffmpeg 输出中的 Duration: 00:01:02.40 为秒。"""
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if not m:
        return 0.0
    h, mi, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h * 3600 + mi * 60 + s


def parse_resolution(text: str) -> str:
    """解析流信息中的分辨率，如 1920x1080。"""
    m = re.search(r"(\d{2,5})x(\d{2,5})", text)
    if not m:
        return "unknown"
    return f"{m.group(1)}x{m.group(2)}"


def cmd_info(video: str) -> int:
    """提取视频元信息。"""
    if not FFMPEG:
        print("❌ 未找到 ffmpeg，请先安装：winget install ffmpeg，或下载 https://ffmpeg.org 并加入 PATH")
        return 1
    proc = run([FFMPEG, "-hide_banner", "-i", video])
    text = proc.stderr.decode("utf-8", errors="replace")
    duration = parse_duration_text(text)
    resolution = parse_resolution(text)
    fps_m = re.search(r"(\d+(?:\.\d+)?)\s*fps", text)
    fps = fps_m.group(1) if fps_m else "unknown"
    vcodec_m = re.search(r"Video:\s*([\w]+)", text)
    vcodec = vcodec_m.group(1) if vcodec_m else "unknown"
    acodec_m = re.search(r"Audio:\s*([\w]+)", text)
    acodec = acodec_m.group(1) if acodec_m else "无音轨"
    print("📹 视频元信息：")
    print(f"  时长      : {duration:.1f} 秒 ({duration/60:.1f} 分钟)")
    print(f"  分辨率    : {resolution}")
    print(f"  帧率      : {fps} fps")
    print(f"  视频编码  : {vcodec}")
    print(f"  音频编码  : {acodec}")
    print(f"  文件大小  : {os.path.getsize(video)/1024/1024:.1f} MB")
    return 0


def cmd_detect_shots(video: str, threshold: float, out: str) -> int:
    """基于 scene 检测做镜头切分，输出 shots.json。"""
    if not FFMPEG:
        print("❌ 未找到 ffmpeg，请先安装：winget install ffmpeg")
        return 1
    if not os.path.isfile(video):
        print(f"❌ 视频文件不存在：{video}")
        return 1
    vf = f"select='gt(scene,{threshold})',showinfo"
    proc = run([FFMPEG, "-hide_banner", "-i", video, "-vf", vf, "-an", "-f", "null", "-"])
    text = proc.stderr.decode("utf-8", errors="replace")
    times = []
    for m in re.finditer(r"pts_time:(\d+(?:\.\d+)?)", text):
        t = float(m.group(1))
        if t > 0.5:  # 忽略片头极小偏移
            times.append(t)
    times = sorted(set(round(t, 1) for t in times))
    # 组装镜头列表（起点 0）
    boundaries = [0.0] + times
    shots = []
    for i in range(len(boundaries)):
        start = boundaries[i]
        end = boundaries[i + 1] if i + 1 < len(boundaries) else None
        if end is None:
            # 用视频时长兜底
            proc2 = run([FFMPEG, "-hide_banner", "-i", video])
            end = parse_duration_text(proc2.stderr.decode("utf-8", errors="replace"))
        if end <= start:
            continue
        shots.append({
            "index": len(shots) + 1,
            "start": round(start, 1),
            "end": round(end, 1),
            "duration": round(end - start, 1),
        })
    with open(out, "w", encoding="utf-8") as f:
        json.dump(shots, f, ensure_ascii=False, indent=2)
    print(f"🔍 镜头切分完成：共 {len(shots)} 个镜头（阈值 {threshold}）")
    for s in shots[:20]:
        print(f"  Shot {s['index']:02d}: {s['start']:.1f}s - {s['end']:.1f}s ({s['duration']:.1f}s)")
    if len(shots) > 20:
        print(f"  ... 其余 {len(shots)-20} 个镜头见 {out}")
    if len(shots) < 2:
        print("⚠️ 检测到镜头过少，视频可能为静态/PPT 类，建议改用段落切分策略。")
    if len(shots) > 60:
        print("⚠️ 镜头数量过多，可提高阈值（如 0.4）重新检测以减少过切。")
    print(f"✅ 已保存：{out}")
    return 0


def fmt_ts(sec: float) -> str:
    """秒 -> 00:00.0 格式。"""
    m, s = divmod(int(sec * 10), 10)
    return f"{m//60:02d}:{m%60:02d}.{s}"


def cmd_extract_frames(video: str, shots_json: str, out_dir: str) -> int:
    """按镜头边界抽代表帧。"""
    if not FFMPEG:
        print("❌ 未找到 ffmpeg")
        return 1
    if not os.path.isfile(shots_json):
        print(f"❌ 镜头文件不存在：{shots_json}（先运行 --detect-shots）")
        return 1
    with open(shots_json, "r", encoding="utf-8") as f:
        shots = json.load(f)
    os.makedirs(out_dir, exist_ok=True)
    count = 0
    for s in shots:
        start, end = s["start"], s["end"]
        mid = (start + end) / 2
        fname = f"shot_{s['index']:02d}_{fmt_ts(start).replace(':','.')}-{fmt_ts(end).replace(':','.')}.jpg"
        out_path = os.path.join(out_dir, fname)
        proc = run([FFMPEG, "-hide_banner", "-y", "-ss", str(mid), "-i", video,
                    "-frames:v", "1", "-q:v", "2", out_path])
        if proc.returncode != 0:
            # 中段抽帧失败，尝试起止点附近
            for ts in (start + 0.2, end - 0.2):
                if ts <= start or ts >= end:
                    continue
                proc = run([FFMPEG, "-hide_banner", "-y", "-ss", str(ts), "-i", video,
                            "-frames:v", "1", "-q:v", "2", out_path])
                if proc.returncode == 0:
                    break
        if os.path.isfile(out_path) and os.path.getsize(out_path) > 0:
            count += 1
            print(f"  ✓ {fname}")
        else:
            print(f"  ✗ {fname} 抽帧失败")
    print(f"✅ 抽帧完成：{count}/{len(shots)} 张代表帧 -> {out_dir}")
    return 0


def cmd_extract_audio(video: str, out_dir: str) -> int:
    """分离音轨为 wav。"""
    if not FFMPEG:
        print("❌ 未找到 ffmpeg")
        return 1
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(video))[0]
    out_path = os.path.join(out_dir, base + ".wav")
    proc = run([FFMPEG, "-hide_banner", "-y", "-i", video, "-vn", "-ac", "2", out_path])
    if proc.returncode != 0 or not os.path.isfile(out_path):
        print("⚠️ 音频提取失败，视频可能无音轨。")
        return 1
    print(f"✅ 音轨已分离：{out_path} ({os.path.getsize(out_path)/1024/1024:.1f} MB)")
    return 0


def cmd_download(url: str, out_dir: str) -> int:
    """通过 yt-dlp 下载视频。"""
    if not YTDLP:
        print("❌ 未找到 yt-dlp。安装：pip install yt-dlp，或下载 exe 后加入 PATH。")
        print("   也可以手动下载视频后上传，继续后续流程。")
        return 1
    os.makedirs(out_dir, exist_ok=True)
    print("⬇️  正在下载（最高 1080P）...")
    proc = run([YTDLP, "-f", "bv*[height<=1080]+ba/b[height<=1080]",
                "--merge-output-format", "mp4", "-o", os.path.join(out_dir, "%(title)s.%(ext)s"), url],
               capture=False)
    if proc.returncode != 0:
        print("❌ 下载失败（可能受平台反爬限制）。请手动下载后上传。")
        return 1
    print("✅ 下载完成，文件位于 downloads/ 目录。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="阿德视频反推大师 - 视频预处理工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_info = sub.add_parser("info", help="提取视频元信息")
    p_info.add_argument("video")

    p_shots = sub.add_parser("detect-shots", help="镜头切分")
    p_shots.add_argument("video")
    p_shots.add_argument("--threshold", type=float, default=0.3, help="scene 检测阈值 0-1，默认 0.3")
    p_shots.add_argument("--out", default="shots.json", help="输出文件，默认 shots.json")

    p_frames = sub.add_parser("extract-frames", help="按镜头抽帧")
    p_frames.add_argument("video")
    p_frames.add_argument("--shots", required=True, help="shots.json 路径")
    p_frames.add_argument("--out-dir", default="frames", help="输出目录，默认 frames")

    p_audio = sub.add_parser("extract-audio", help="分离音轨")
    p_audio.add_argument("video")
    p_audio.add_argument("--out-dir", default="audio", help="输出目录，默认 audio")

    p_dl = sub.add_parser("download", help="下载视频链接")
    p_dl.add_argument("url")
    p_dl.add_argument("--out-dir", default="downloads", help="输出目录，默认 downloads")

    args = parser.parse_args()

    if args.cmd == "info":
        return cmd_info(args.video)
    if args.cmd == "detect-shots":
        return cmd_detect_shots(args.video, args.threshold, args.out)
    if args.cmd == "extract-frames":
        return cmd_extract_frames(args.video, args.shots, args.out_dir)
    if args.cmd == "extract-audio":
        return cmd_extract_audio(args.video, args.out_dir)
    if args.cmd == "download":
        return cmd_download(args.url, args.out_dir)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
