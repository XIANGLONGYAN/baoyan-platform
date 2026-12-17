import { identify, inspectPage, inspectZhihuLogin } from "./reader.js";

const origins = new Set(/* workbench-origins */ [
  "https://yanluai.cn",
  "http://localhost:5173",
  "http://127.0.0.1:5173",
  "http://127.0.0.1:18476",
]);
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const pending = new Set();
function loginHome(url, original, target) {
  const landed = new URL(url);
  return landed.pathname === "/" &&
    (landed.origin === new URL(original).origin ||
     (target.startsWith("zhihu:") && landed.origin === "https://www.zhihu.com"));
}
async function paired(origin, userId) {
  const { binding } = await chrome.storage.local.get("binding");
  return !!userId && binding?.origin === origin && binding.userId === userId;
}
let bindingQueue = Promise.resolve();
chrome.action.onClicked.addListener((tab) => {
  bindingQueue = bindingQueue.catch(() => {}).then(() => bindTab(tab));
});
async function bindTab(tab, expected) {
  let ok = false;
  let different = false;
  try {
    if (tab.incognito) throw new Error("private window");
    let identity;
    try {
      identity = await chrome.tabs.sendMessage(tab.id, { action: "identify" });
    } catch {
      // Installation can happen while the workbench is already open.
      const current = await chrome.tabs.get(tab.id);
      if (!origins.has(new URL(current.url).origin))
        throw new Error("not a workbench");
      await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        files: ["bridge.js"],
      });
      identity = await chrome.tabs.sendMessage(tab.id, { action: "identify" });
    }
    const { userId, origin } = identity;
    const { binding } = await chrome.storage.local.get("binding");
    different = !!(binding && userId && origins.has(origin) &&
      (binding.origin !== origin || binding.userId !== userId));
    if (!expected && !binding && userId && origins.has(origin)) {
      await showConfirmation(tab, { userId, origin });
      return "opened";
    }
    if (
      (!expected || (origin === expected.origin && userId === expected.userId)) &&
      origins.has(origin) &&
      userId &&
      !different
    ) {
      if (expected) await chrome.storage.local.set({ binding: { origin, userId } });
      await chrome.tabs.sendMessage(tab.id, { action: "connected" });
      ok = true;
    }
  } catch {
    /* Not a signed-in workbench page. */
  }
  await chrome.action.setBadgeText({ tabId: tab.id, text: ok ? "✓" : "!" });
  await chrome.action.setTitle({
    tabId: tab.id,
    title: ok
      ? "已绑定当前工作台账号"
      : "请在已登录工作台绑定；其他账号请使用独立浏览器配置",
  });
  return ok ? "ready" : different ? "different" : "unavailable";
}

// Offer a one-click handoff only on first installation, never on update.
// Only the extension's own confirmation page may initiate this binding.
chrome.runtime.onInstalled.addListener(({reason}) => {
  if (reason === "install" || reason === "update")
    bindingQueue = bindingQueue.catch(() => {}).then(() => offerConnection(reason)).catch(() => {});
});
async function offerConnection(reason) {
  const patterns = [...origins].map(origin => {
    const url = new URL(origin);
    return url.protocol + "//" + url.hostname + "/research*";
  });
  const tabs = (await chrome.tabs.query({url:patterns})).filter(tab => {
    if (!tab.url || tab.incognito) return false;
    const url = new URL(tab.url);
    return origins.has(url.origin) && (url.pathname === "/research" || url.pathname.startsWith("/research/"));
  });
  await Promise.allSettled(tabs.map(tab =>
    chrome.scripting.executeScript({target:{tabId:tab.id},files:["bridge.js"]})));
  if (reason !== "install" || tabs.length !== 1) return;
  const tab = tabs[0];
  const identity = await chrome.tabs.sendMessage(tab.id, {action:"identify"});
  if (!identity?.userId || !origins.has(identity.origin)) return;
  await showConfirmation(tab, {userId:identity.userId, origin:identity.origin});
}
async function showConfirmation(tab, identity) {
  for (const [key, target] of Object.entries(await chrome.storage.session.get(null))) {
    if (target.tabId !== tab.id) continue;
    if (target.until > Date.now() && target.userId === identity.userId && target.origin === identity.origin) {
      const existing = await chrome.tabs.get(target.offerTab).catch(() => null);
      if (existing && existing.url === chrome.runtime.getURL("connect.html#" + key)) {
        await chrome.tabs.update(existing.id, {active:true});
        return;
      }
    }
    await chrome.storage.session.remove(key);
  }
  const ticket = crypto.randomUUID();
  const offer = await chrome.tabs.create({windowId:tab.windowId,url:chrome.runtime.getURL("connect.html#"+ticket)});
  await chrome.storage.session.set({[ticket]:{...identity,tabId:tab.id,offerTab:offer.id,until:Date.now()+600000}});
}
async function dismissOffer(target) {
  await chrome.tabs.sendMessage(target.tabId, {action:"offer-closed"}).catch(() => {});
}
chrome.tabs.onRemoved.addListener((tabId) => {
  bindingQueue = bindingQueue.catch(() => {}).then(async () => {
    for (const [key, target] of Object.entries(await chrome.storage.session.get(null))) {
      if (target.offerTab !== tabId && target.tabId !== tabId) continue;
      await chrome.storage.session.remove(key);
      if (target.offerTab === tabId) await dismissOffer(target);
    }
  }).catch(() => {});
});
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg?.action === "offer-connection" && sender.id === chrome.runtime.id &&
      sender.frameId === 0 && sender.tab?.active && !sender.tab.incognito && origins.has(sender.origin)) {
    bindingQueue = bindingQueue.catch(() => {}).then(async () => {
      reply({state:await bindTab(sender.tab)});
    }).catch(() => reply({}));
    return true;
  }
  if (sender.id !== chrome.runtime.id || typeof msg?.ticket !== "string" ||
      sender.url?.split("#")[0] !== chrome.runtime.getURL("connect.html")) return;
  const {ticket} = msg;
  bindingQueue = bindingQueue.catch(() => {}).then(async () => {
    const target = (await chrome.storage.session.get(ticket))[ticket];
    if (!target || Date.now() > target.until) {
      await chrome.storage.session.remove(ticket);
      if (target) await dismissOffer(target);
      return reply({});
    }
    if (sender.tab?.id !== target.offerTab) return reply({});
    if (msg.action === "describe") return reply({origin:target.origin});
    if (msg.action === "skip") {
      await chrome.storage.session.remove(ticket);
      await dismissOffer(target);
      return reply({});
    }
    if (msg.action !== "connect") return reply({});
    await chrome.storage.session.remove(ticket);
    const ok = await bindTab(await chrome.tabs.get(target.tabId), target) === "ready";
    if (ok) await chrome.tabs.update(target.tabId,{active:true});
    else await dismissOffer(target);
    reply({ok});
  }).catch(()=>reply({}));
  return true;
});
chrome.runtime.onConnect.addListener((port) => {
  const sender = port.sender;
  if (
    port.name !== "yanlu-local-reader-v2" ||
    !origins.has(sender?.origin) ||
    sender.frameId !== 0 ||
    sender.tab?.id == null
  )
    return port.disconnect();
  let closed = false;
  let started = false;
  let signalled = false;
  let userApproved = false;
  let activeUser;
  let tabId;
  const post = (value) => {
    if (!closed) port.postMessage(value);
  };
  const cleanup = async () => {
    if (tabId != null) {
      const id = tabId;
      tabId = undefined;
      await chrome.tabs.remove(id).catch(() => {});
    }
  };
  port.onDisconnect.addListener(() => {
    closed = true;
    void cleanup();
  });
  port.onMessage.addListener(async (job) => {
    if (started && job.action === 'resume') {
      if (signalled && await paired(sender.origin, activeUser)) userApproved = true;
      return;
    }
    if (started) return;
    started = true;
    activeUser = job.userId;
    let key;
    try {
      if (!(await paired(sender.origin, job.userId)))
        return post({ status: "unpaired" });
      if (job.action === "ping") return post({ status: "ready", zhihuStatus: true });
      if (job.action === "zhihu-status") {
        if (closed) return;
        // Open exactly the tab whose state is being checked. Leave the official
        // tab open if the workbench closes the panel or stops listening.
        const loginTab = await chrome.tabs.create({
          url: "https://www.zhihu.com/signin", active: true,
          windowId: sender.tab.windowId, openerTabId: sender.tab.id,
        });
        const deadline = Date.now() + 5 * 60 * 1000;
        let previous;
        while (!closed && Date.now() < deadline && await paired(sender.origin, job.userId)) {
          const tab = await chrome.tabs.get(loginTab.id).catch(() => null);
          if (!tab) break;
          let state = "unknown";
          if (tab.status === "complete" && tab.url?.startsWith("https://www.zhihu.com/")) {
            const results = await chrome.scripting.executeScript({
              target: {tabId: loginTab.id}, func: inspectZhihuLogin,
            }).catch(() => []);
            state = results[0]?.result ?? "unknown";
          }
          if (state !== previous && !closed && await paired(sender.origin, job.userId)) {
            previous = state;
            post({status: "zhihu-state", state});
          }
          await wait(1500);
        }
        return post({status: "zhihu-done"});
      }
      const target = identify(job.url);
      if (job.action !== "read" || !target || !job.itemId)
        return post({ status: "unavailable" });
      key = JSON.stringify([sender.origin, job.userId, job.itemId]);
      if (pending.has(key)) {
        key = undefined;
        return post({ status: "unavailable" });
      }
      pending.add(key);
      if (closed) return;
      tabId = (await chrome.tabs.create({ url: job.url, active: false })).id;
      if (closed) return;
      post({ status: "reading" });
      let returned = false;
      let readableCandidate;
      let readableSince = 0;
      let deadline = Date.now() + 30000;
      while (!closed && Date.now() < deadline) {
        const tab = await chrome.tabs.get(tabId);
        if (tab.status === "complete" || (tab.url && identify(tab.url) === target)) {
          if (!tab.url) return post({ status: "unavailable" });
          const [{ result }] = await chrome.scripting.executeScript({
            target: { tabId },
            func: inspectPage,
            args: [target, job.url, tab.url, identify(tab.url) === target],
          });
          if (closed) break;
          if (result?.status !== 'ok') {
            readableCandidate = undefined;
            readableSince = 0;
          }
          if (result?.status === "login_required" && !signalled) {
            signalled = true;
            deadline = Date.now() + 8 * 60 * 1000;
            post({ status: "login_required" });
          } else if (result?.status === "ok") {
            if (signalled && target.startsWith('zhihu:') && !userApproved) {
              await wait(1500);
              continue;
            }
            if (tab.status !== "complete") {
              await wait(signalled ? 1500 : 450);
              continue;
            }
            const candidate = JSON.stringify([result.url, result.text, result.truncated]);
            if (candidate !== readableCandidate) {
              readableCandidate = candidate;
              readableSince = Date.now();
            }
            if (Date.now() - readableSince < 1500) {
              await wait(450);
              continue;
            }
            if (
              identify(result.url) !== target ||
              !(await paired(sender.origin, job.userId))
            )
              return post({ status: "unavailable" });
            return post({ ...result, requestedUrl: job.url });
          } else if (
            signalled &&
            !returned &&
            loginHome(tab.url, job.url, target)
          ) {
            returned = true;
            await chrome.tabs.update(tabId, { url: job.url });
          } else if (result?.status === "unavailable")
            return post({ status: "unavailable" });
        }
        await wait(signalled ? 1500 : 450);
      }
      post({ status: "unavailable" });
    } catch {
      post({ status: "unavailable" });
    } finally {
      if (key) pending.delete(key);
      await cleanup();
    }
  });
});
