# 视频预处理工具说明（Video Analysis Notes）

模块 1 的参考文档。`scripts/video_analyze.py` 基于 ffmpeg（必需）与 yt-dlp（可选）实现，零额外 Python 依赖（仅标准库）。

## 一、前置依赖

| 工具 | 必需性 | 安装方式（Windows） |
|---|---|---|
| ffmpeg | 必需 | `winget install ffmpeg` 或下载 https://ffmpeg.org 的 release 包并加入 PATH |
| yt-dlp | 可选（仅链接下载） | `pip install yt-dlp` 或下载 exe 加入 PATH |

脚本会自动检测依赖，缺失时给出中文提示。

## 二、命令用法

```
python scripts/video_analyze.py --info <视频路径>
python scripts/video_analyze.py --detect-shots <视频路径> [--threshold 0.3] [--out shots.json]
python scripts/video_analyze.py --extract-frames <视频路径> --shots shots.json [--out-dir frames]
python scripts/video_analyze.py --extract-audio <视频路径> [--out-dir audio]
python scripts/video_analyze.py --download <视频链接> [--out-dir downloads]
```

## 三、镜头切分（Shot Detection）细节

- 实现：`ffmpeg -i input -vf "select='gt(scene,THRESHOLD)',showinfo" -f null -`，解析 `pts_time` 得到镜头边界。
- 阈值 `--threshold`（0-1）：默认 0.3。调参建议：
  - 剪辑频繁的短视频 / 快剪预告片 → 0.4-0.5（减少过度切分）
  - 缓慢长镜头 / 纪录片 → 0.2-0.25（捕捉弱切点）
  - 结果镜头数 < 2 → 改为段落切分策略（按内容/对话段落人工划分），并告知用户
  - 结果镜头数 > 60（对 10 分钟视频）→ 提高阈值重跑，或合并视觉差异极小的相邻镜头
- 输出 shots.json 结构：
  ```json
  [
    {"index": 1, "start": 0.0, "end": 3.5, "duration": 3.5},
    {"index": 2, "start": 3.5, "end": 8.1, "duration": 4.6}
  ]
  ```

## 四、抽帧策略

- 每个镜头取中段帧为代表帧；运动剧烈的镜头（如打斗、快速跟拍）抽 2 帧：镜头 15% 处 + 85% 处。
- 抽帧命令：`ffmpeg -ss <秒> -i <视频> -frames:v 1 -q:v 2 <输出.jpg>`
- 代表帧命名：`shot_<两位编号>_<起-止秒>.jpg`，如 `shot_03_009.2-013.8.jpg`。
- 若某帧模糊（运动模糊/对焦失败），尝试 ±0.5 秒附近重抽，选清晰帧。

## 五、音轨分离

- 提取音频：`ffmpeg -i <视频> -vn -ac 2 <audio/audio.wav>`（wav 便于分析；体积敏感时用 mp3）。
- 语音识别：优先使用用户环境已连接的语音转写工具/Connector；无工具时输出"台词待补充"，请用户提供字幕文本。
- 硬字幕 OCR：有可用 OCR 工具时执行；无工具时提示用户粘贴字幕文本。OCR 文本带时间戳保存到 `audio/subtitles.txt`。

## 六、链接下载（yt-dlp）

```
yt-dlp -f "bv*[height<=1080]+ba/b[height<=1080]" --merge-output-format mp4 <链接>
```

- 支持的平台：YouTube、B站、抖音、快手（部分受限）、微博视频等 yt-dlp 支持的站点。
- 抖音/快手等可能有反爬限制导致失败：提示用户手动下载上传，并继续后续流程。
- 下载产物统一存到 `downloads/`，并在预处理前提示用户确认文件。

## 七、常见失败处理

| 现象 | 原因 | 处理 |
|---|---|---|
| `ffmpeg not found` | 未安装/未入 PATH | 指导安装并重试；或让用户提供已转好的 MP4 |
| 场景检测 0 输出 | 视频为纯静态画面 | 段落切分策略 |
| 抽帧全黑 | 视频含淡入淡出起始段 | 跳过黑帧段，取镜头中段 |
| 音频提取为空 | 无音轨 | 声音资产标注"无音轨"，跳过配乐/台词分析 |
