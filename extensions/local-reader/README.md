# 本机原文阅读器

工作台账号先收藏原文。服务器未能取得正文时，工作台可调用本浏览器，阅读已登录账号在原站能够看到的内容。支持桌面 Chrome / Edge 的 Manifest V3 扩展。

1. 将工作台提供的扩展 ZIP 解压到固定目录。开发者可直接使用本目录。
2. 在 Chrome 的 `chrome://extensions` 或 Edge 的 `edge://extensions` 开启开发者模式，选择「加载已解压的扩展」，选中含 `manifest.json` 的目录。
3. 打开已登录的研路工作台，点击浏览器工具栏中的「研路 · 本机原文阅读器」。对勾（✓）表示绑定成功。浏览器配置文件一次绑定一个工作台账号。其他工作台账号请使用各自的浏览器配置文件。
4. 保持该工作台页面打开。扩展使用当前浏览器可访问的页面在后台读取原文。遇到平台验证，工作台保留链接并提示正文待补。微信和小红书的后台标签在八分钟内取得有效会话时，阅读器会继续尝试读取。已安装阅读器时，请下载 1.1.2 或更新版，并在扩展管理页重新加载。

微信支持公众号文章，知乎支持 zhihu.com / www.zhihu.com 的公开可读取具体回答、问题描述，以及 zhuanlan.zhihu.com 专栏文章，小红书支持含完整笔记 ID 的笔记链接。知乎答案在文章内按回答 ID 定位。短链缺少可核验身份、站点阻止访问、正文折叠或页面结构无法识别时，工作台可以继续保留链接。知乎要求登录或验证时，阅读器结束本次后台读取，工作台保留原链接并提示正文待补。图片、评论和推荐列表不作为正文。

## 工作台对接

页面在 `document.documentElement.dataset.yanluReaderUser` 写入当前登录用户 ID，退出时删除。允许的工作台为 `https://yanluai.cn` 或开发用的 `http://localhost:5173`、`http://127.0.0.1:5173`。每次点击绑定及阅读开始、交付结果时，扩展通过工作台自己的认证接口核对账号。阅读还会核对该账号收藏 ID、有效状态与原始链接。扩展本地只保存绑定账号 ID 和工作台来源。浏览器负责站点的登录会话。

工作台用同源 `postMessage` 传入一个 MessagePort。

```js
const {port1, port2} = new MessageChannel();
port1.onmessage = ({data}) => handleReaderStatus(data);
window.postMessage({
  channel: 'yanlu-local-reader-v2', action: 'read',
  userId, itemId, url, requestId: crypto.randomUUID(),
}, location.origin, [port2]);
```

`ping` 需要 userId、requestId，回复 `ready` 或 `unpaired`。点击工具栏绑定成功会触发 `yanlu-reader-connected` 页面事件。`read` 可能依次收到 `reading`、`login_required` 和终态 `ok`、`cancelled`、`verification_required` 或 `unavailable`。成功结果带原请求的 `requestedUrl`、核验过的实际 `url`、可见正文 `text` 及 `truncated`。长度上限 40000 个 Unicode 码点。页面结束或撤销任务时，通过同一端口发送 `{action:'cancel'}`，随后关闭端口。账号切换和页面卸载也会终止对应任务。工作台保存结果时仍须核对归属、目标链接及版本。

## 验证

`node --test extensions/local-reader/tests/reader.test.mjs` 检查平台链接身份及权限清单。前端构建后，用项目环境的 Playwright 和完整 Chromium 运行 `python extensions/local-reader/tests/test_browser.py`。CI 在临时配置里安装本次构建的生产 ZIP，通过本机合成网站验证绑定、微信/小红书受控等待路径、知乎遇门槛终止、撤权及 Unicode 正文写回资料库。知乎显式登录后续读由后续独立 PR #97 承接，不属于本公共阅读器。

扩展采用 Chrome 官方 [消息通信](https://developer.chrome.com/docs/extensions/develop/concepts/messaging) 和 [限定标签下的脚本执行](https://developer.chrome.com/docs/extensions/reference/api/scripting)。
