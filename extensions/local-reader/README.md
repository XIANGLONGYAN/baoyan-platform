# 本机原文阅读器

工作台账号先收藏原文。服务器未能取得正文时，工作台可调用本浏览器，阅读已登录账号在原站能够看到的内容。支持桌面 Chrome / Edge 的 Manifest V3 扩展。

1. 将工作台提供的扩展 ZIP 解压到固定目录。开发者可直接使用本目录。
2. 在 Chrome 的 `chrome://extensions` 或 Edge 的 `edge://extensions` 开启开发者模式，选择「加载已解压的扩展」，选中含 `manifest.json` 的目录。
3. 打开已登录的研路工作台，点击浏览器工具栏中的「研路 · 本机原文阅读器」。对勾（✓）表示绑定成功。浏览器配置文件一次绑定一个工作台账号。其他工作台账号请使用各自的浏览器配置文件。
4. 保持该工作台页面打开。微信和小红书按既有受控等待流程读取。知乎首次报告登录或验证后保持暂停，即使遮罩消失也不自动读；本人在官方页面确认原文合法可见后，回工作台点“已在官方页面确认可读，继续补读”。桥接会再次核对本人工作台身份、原收藏、URL和同一port，才允许继续。已安装阅读器时，重新下载并加载本次构建的1.1.4 ZIP。

微信支持公众号文章，知乎支持 zhihu.com / www.zhihu.com 的具体问题/回答以及 zhuanlan.zhihu.com 专栏，小红书支持完整笔记ID链接。裸域与www只对同文章身份等价，不支持任意子域。知乎回答按问题和回答ID定位。专栏登录流程回主站首页时只回确切原文一次；仍须本人显式继续才交付正文。任务仅在当前工作台页有效，刷新后须重开原收藏；错文章、隐藏/折叠正文、验证未完成时不交付。图片、评论、推荐不作为正文。

## 工作台对接

页面在 `document.documentElement.dataset.yanluReaderUser` 写入当前登录用户 ID，退出时删除。正式包仅连接 `https://yanluai.cn`。开发服务器及源码另支持 `http://localhost:5173`、`http://127.0.0.1:5173`、`http://127.0.0.1:18476`。每次点击绑定及阅读开始、交付结果时，扩展通过工作台自己的认证接口核对账号。阅读还会核对该账号收藏 ID、有效状态与原始链接。扩展本地只保存绑定账号 ID 和工作台来源。浏览器负责站点的登录会话。

工作台用同源 `postMessage` 传入一个 MessagePort。

```js
const {port1, port2} = new MessageChannel();
port1.onmessage = ({data}) => handleReaderStatus(data);
window.postMessage({
  channel: 'yanlu-local-reader-v2', action: 'read',
  userId, itemId, url, requestId: crypto.randomUUID(),
}, location.origin, [port2]);
```

`ping` 需要 userId、requestId，回复 `ready` 或 `unpaired`。平台连接的“登录知乎”另发出 zhihu-status。绑定后，阅读器打开并在本机核对该次知乎登录页或首页，只回传已登录、未登录或待确认。标签关闭后保留最后一次确认，重开平台连接后可以重新检查。点击工具栏绑定成功会触发 `yanlu-reader-connected` 页面事件。`read` 可能依次收到 `reading`、`login_required` 和终态 `ok`、`cancelled`、`verification_required` 或 `unavailable`。成功结果带原请求的 `requestedUrl`、核验过的实际 `url`、可见正文 `text` 及 `truncated`。长度上限 40000 个 Unicode 码点。页面结束或撤销任务时，通过同一端口发送 `{action:'cancel'}`，随后关闭端口。账号切换和页面卸载也会终止对应任务。工作台保存结果时仍须核对归属、目标链接及版本。

## 本地体验 18486

正式构建的权限清单、页面脚本和后台脚本只接受 https://yanluai.cn 作为工作台来源。本地体验包只接受 127.0.0.1 的指定端口。切换工作台账号后请重新核对绑定状态。

前端依赖已安装后，在项目根目录用 Node 24 运行 `node frontend/scripts/preview-reader.ts`。解压 `var/reader-preview-18486/assets/local-article-reader.zip`，按上面的步骤单独加载，在已登录的 `http://127.0.0.1:18486` 工作台绑定。体验包只连接这个工作台来源。请使用独立浏览器配置，避免同时加载其他版本。

命令不会覆盖正式包。如果体验页提供下载，请仅在本地服务把 `/assets/local-article-reader.zip` 映射到该体验 ZIP。前端构建后，运行 `python extensions/local-reader/tests/test_browser.py --preview-18486` 使用合成页面验证体验包。

## 验证

`node --test extensions/local-reader/tests/reader.test.mjs` 检查平台链接身份及权限清单。前端构建后，用项目环境的 Playwright 和完整 Chromium 运行 `python extensions/local-reader/tests/test_browser.py`。CI 在临时配置里安装本次构建的生产 ZIP，通过本机合成网站验证绑定、微信/小红书受控等待、知乎门槛后暂停及本人显式继续、同文章裸域重定向、撤权及Unicode正文写回。本分支为#97显式恢复实现；公共#111已合入main，遇门槛即终止，不含#97的显式继续协议。

扩展采用 Chrome 官方 [消息通信](https://developer.chrome.com/docs/extensions/develop/concepts/messaging) 和 [限定标签下的脚本执行](https://developer.chrome.com/docs/extensions/reference/api/scripting)。
