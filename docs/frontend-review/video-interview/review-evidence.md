# 视频面试复审依据

**容量与计费**。在仓库根运行 `backend/.venv/bin/python -m pytest -q backend/tests/test_video_interview.py`。测试将文字命令填满后提交视频，从两个独立 FastAPI 实例争用最后一个名额，并检查实际入队数。其余用例使用实际 SQLite Huey 消息、同一 worker 入口和注入的模型响应，验证掉包重放、重复投递、三次失败、换账号读取回执和中断恢复。结果保存之后才通知浏览器；供应商执行与本机落盘之间仍有故障窗口。

**中文识别资源**。上游地址、ZIP 摘要、包摘要和全部逐文件摘要见 [model-files.json](model-files.json)。用官方 ZIP 独立复验可运行：

```sh
curl -fL https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip -o /tmp/vosk-cn-0.22.zip
python3.12 scripts/check_interview_model.py --upstream-zip /tmp/vosk-cn-0.22.zip --archive frontend/dist/assets/speech/cn-0.22.tar.gz
```

本次重新下载并逐项比对通过。去掉顶层目录后的 14 个普通文件一致，共 68,292,271 字节，含声学模型、解码图、i-vector 提取器、配置和 README。CI 对生产构建中的副本重新核对清单，并用该副本实际识别普通话。

**可视内容**。视频为 60 秒无声 H.264，1600×900，25 fps。中央为一名女性，两侧各两名人物，位于面试桌后。已查看六处间隔采样、静帧和页面截图。[时间采样](contact-sheet.jpg)；[预览截图](three-round-practice.jpg)。截图右侧为浏览器测试摄像头。所提供原片和打包 MP4 的 H.264 码流 SHA-256 均为 `7be1d42395aed27622dfddf2e968a0472ada131b07ac5bce73f304c00ca37afe`。制作者确认来源为本人 AI 生成；授权记录见 [素材说明](../../../frontend/src/modules/interview/media/LICENSE.txt)。

**浏览器与模型的验证范围**。CI 的 video interview 步骤用生产构建、中文语音 WAV、真实本地识别器、两个已验证测试账号和持久队列，产出 browser.log、model.log 和页面截图。浏览器使用测试摄像头，TTS 和付费供应商使用测试适配器。测试断言三轮文本、两次追问、转写收尾、轨道释放、跨标签账号切换、失败后重试以及慢回复切题。本地通过同一入口用普通话录音测试；最终文本包含“我主要负责数据”。

真实 DeepSeek 验收单独运行。由具有已授权配置的操作者设置服务端模型环境变量和 VIDEO_ASR_WAV，以 `VIDEO_PROOF_LIVE=1 backend/.venv/bin/python frontend/tests/video_interview_browser.py` 执行。该模式只接受官方 API 地址，三轮使用两次真实付费追问，输出模型名、用量与问答轮次。CI 不持有该密钥；真实调用报告待补。
