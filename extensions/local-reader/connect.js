const ticket = location.hash.slice(1);
const button = document.querySelector("#connect");
const site = document.querySelector("#site");
const statusLine = document.querySelector("[role=status]");
function fallback() {
  statusLine.textContent = "请回到已登录的工作台，在浏览器扩展菜单中点击研路阅读器。";
}
document.querySelector("#skip").onclick = () => {
  button.disabled = true;
  chrome.runtime.sendMessage({ticket,action:"skip"}).finally(() => window.close());
};
chrome.runtime.sendMessage({ticket,action:"describe"}).then(({origin}) => {
  site.textContent = origin ? "连接当前登录的工作台账号 · " + origin : "本次连接已过期";
  if (origin) button.disabled = false;
  else fallback();
}).catch(fallback);
button.onclick = async () => {
  button.disabled = true;
  try {
    const result = await chrome.runtime.sendMessage({ticket,action:"connect"});
    if (result.ok) return window.close();
  } catch { /* The workbench tab may have closed. */ }
  fallback();
};
