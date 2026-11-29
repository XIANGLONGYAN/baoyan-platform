# 视频面试复审依据

**容量与计费**。在仓库根运行 `backend/.venv/bin/python -m pytest -q backend/tests/test_video_interview.py`。测试将文字命令填满后提交视频，从两个独立 FastAPI 实例争用最后一个名额，并检查实际入队数。其余用例使用实际 SQLite Huey 消息、同一 worker 入口和注入的模型响应，验证掉包重放、重复投递、三次失败、换账号读取回执和中断恢复。结果保存之后才通知浏览器；供应商执行与本机落盘之间仍有故障窗口。

**中文识别资源**。上游地址、ZIP 摘要、包摘要和全部逐文件摘要见 [model-files.json](model-files.json)。用官方 ZIP 独立复验可运行：

```sh
mkdir -p "$TMPDIR/video-interview"
curl -fL https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip -o "$TMPDIR/video-interview/vosk-cn-0.22.zip"
python3.12 scripts/check_interview_model.py --upstream-zip "$TMPDIR/video-interview/vosk-cn-0.22.zip" --archive frontend/dist/assets/speech/cn-0.22.tar.gz
```

本次重新下载并逐项比对通过。去掉顶层目录后的 14 个普通文件一致，共 68,292,271 字节，含声学模型、解码图、i-vector 提取器、配置和 README。CI 对生产构建中的副本重新核对清单，并用该副本实际识别普通话。

**可视内容**。视频为 60 秒无声 H.264，1600×900，25 fps。中央为一名女性，两侧各两名人物，位于面试桌后。已查看六处间隔采样、静帧和页面截图。[时间采样](contact-sheet.jpg)；[预览截图](three-round-practice.jpg)。截图右侧为浏览器测试摄像头。所提供原片和打包 MP4 的 H.264 码流 SHA-256 均为 `7be1d42395aed27622dfddf2e968a0472ada131b07ac5bce73f304c00ca37afe`。制作者确认来源为本人 AI 生成；授权记录见 [素材说明](../../../frontend/src/modules/interview/media/LICENSE.txt)。

**浏览器与模型的验证范围**。CI 的 video interview 步骤用生产构建、中文语音 WAV、真实本地识别器、两个已验证测试账号和持久队列，产出 browser.log、model.log 和页面截图。浏览器使用测试摄像头，TTS 和付费供应商使用测试适配器。测试断言三轮文本、两次追问、转写收尾、轨道释放、跨标签账号切换、失败后重试以及慢回复切题。本地通过同一入口用普通话录音测试；最终文本包含“我主要负责数据”。

真实 DeepSeek 验收单独运行。由具有已授权配置的操作者设置服务端模型环境变量和 VIDEO_ASR_WAV，以 `VIDEO_PROOF_LIVE=1 backend/.venv/bin/python frontend/tests/video_interview_browser.py` 执行。该模式只接受官方 API 地址，三轮使用两次真实付费追问，输出模型名、用量与问答轮次。CI 不持有该密钥；真实调用报告待补。


## 2026-11-29 维护侧接手修复

- 在独立工作树合并main `a8a9b21bd17c924397a22d256a369e4d0732ac38`，解决deploy.yml、package-lock.json、App.tsx及interview/api.ts四处冲突。保留主线材料编辑器旧链接跳转、题库/复盘、信息检索工作台、反馈及所有浏览器检查；视频接口继续通过统一Huey面试队列。
- 本机16项文字/视频面试后端测试、27项前端测试、API生成类型检查、TypeScript和生产构建通过。重新从官方地址取得Vosk ZIP，与构建归档的14个普通文件、长度及SHA-256逐项相同，共68,292,271字节。CI现在也执行upstream-zip比对，不再只核对交付manifest。
- 生产构建在1440px和375px使用真实本地Vosk识别器、普通话合成WAV、真实Cookie账号与SQLite/Huey队列完成三轮问答；失败重试、慢响应使用固定题、跨标签账号切换、私有回答清理和设备轨道结束断言均通过。浏览器TTS、摄像头和模型供应商使用测试适配器。合成录音的实际中文识别文字有明显错误；测试仅证明音频到转写/提交链路，不能作为准确率合格的结论。
- 维护侧实际查看静帧、1440/375px构建截图，并从MP4独立抽取0/15/30/45秒画面核对：五人坐于桌后，女性居中，画面完整。此项补齐画面审读，不替代作者说明生成平台与适用条款。本轮未调用真实DeepSeek，也未伪造视频发布授权。
- 本轮证据留在维护机挂载卷的 `tmp/pr69-rescue/`，包含后端/前端/双宽浏览器日志、原始官方ZIP与采样图。原PR分支补交后以该提交的新CI为准，不沿用旧SHA。
- #144另行复制了视频路由/前端，但未携带本PR的store、worker和识别模型资源；在本PR合入前单独发布会缺少视频执行依赖。它也带回旧resume-review页面，与主线重定向冲突。其入口布局可在#69之后同步，不能靠跳过失败检查交付。#106继续保留其独立的申请联动，不在本次#69引入。
