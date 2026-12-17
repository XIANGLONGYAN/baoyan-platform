(() => {
  const channel = "yanlu-local-reader-v2";
  const origins = /* workbench-origins */ [
    "https://yanluai.cn",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:18476",
  ];
  if (!origins.includes(location.origin) || window.top !== window) return;
  if (globalThis.yanluReaderBridgeActive) return;
  globalThis.yanluReaderBridgeActive = true;
  // A real button click can request the extension-owned confirmation page.
  // Page messages cannot confirm a connection or choose an account.
  document.addEventListener("click", async (event) => {
    if (!event.isTrusted || event.button !== 0) return;
    const button = event.target?.closest?.("button[data-yanlu-connect-reader]");
    if (!button || button.disabled) return;
    let state = "unavailable";
    try {
      const result = await chrome.runtime.sendMessage({ action: "offer-connection" });
      if (["opened", "ready", "different"].includes(result?.state)) state = result.state;
    } catch { /* An extension update can invalidate an existing tab. */ }
    button.dispatchEvent(new CustomEvent("yanlu-reader-offer", { detail: state }));
  }, true);
  const markedUser = () => document.documentElement?.dataset.yanluReaderUser;
  const get = async (path) => {
    const response = await fetch("/web-api" + path, {
      credentials: "same-origin",
      cache: "no-store",
      redirect: "error",
      headers: { Accept: "application/json", "X-Workspace-Client": "web" },
    });
    if (!response.ok) throw new Error("account unavailable");
    return response.json();
  };
  const account = async (id) =>
    !!id &&
    markedUser() === id &&
    (await get("/auth/me")).id === id &&
    markedUser() === id;
  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (sender.id !== chrome.runtime.id) return;
    if (msg?.action === "offer-closed") {
      window.dispatchEvent(new Event("yanlu-reader-offer-closed"));
      reply({});
      return;
    }
    if (msg?.action === "connected") {
      window.dispatchEvent(new Event("yanlu-reader-connected"));
      reply({});
      return;
    }
    if (msg?.action !== "identify") return;
    const id = markedUser();
    account(id).then(
      (ok) => reply(ok ? { userId: id, origin: location.origin } : {}),
      () => reply({}),
    );
    return true;
  });
  window.addEventListener("message", async (event) => {
    const job = event.data;
    const reply = event.ports[0];
    if (
      event.origin !== location.origin ||
      event.source !== window ||
      !reply ||
      job?.channel !== channel ||
      !["ping", "read", "zhihu-status"].includes(job.action) ||
      typeof job.requestId !== "string"
    )
      return;
    let service;
    let observer;
    let ended = false;
    function send(value) {
      reply.postMessage({ ...value, requestId: job.requestId });
    }
    function end(value) {
      if (ended) return;
      ended = true;
      if (value) send(value);
      observer?.disconnect();
      service?.disconnect();
      reply.close();
    }
    async function allowed() {
      if (!(await account(job.userId))) return false;
      if (job.action === "ping" || job.action === "zhihu-status") return true;
      if (typeof job.itemId !== "string" || job.itemId.length > 64)
        return false;
      const item = await get(
        "/information-library/items/" + encodeURIComponent(job.itemId),
      );
      return (
        item.id === job.itemId &&
        item.active &&
        item.url === job.url &&
        ["zhihu", "xhs", "wechat"].includes(item.kind) &&
        markedUser() === job.userId
      );
    }
    reply.onmessage = (e) => {
      if (e.data?.action === "cancel") end({ status: "cancelled" });
      if (e.data?.action === 'resume') {
        void allowed().then(ok => {
          if (ok && !ended) service?.postMessage({action:'resume'});
          else end({status:'cancelled'});
        }, () => end({status:'cancelled'}));
      }
    };
    reply.addEventListener("close", () => end());
    try {
      if (!(await allowed())) return end({ status: "cancelled" });
      if (ended) return;
      observer = new MutationObserver((records) => {
        if (
          records.some((r) => r.oldValue !== job.userId) ||
          markedUser() !== job.userId
        )
          end({ status: "cancelled" });
      });
      observer.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-yanlu-reader-user"],
        attributeOldValue: true,
      });
      service = chrome.runtime.connect({ name: channel });
      service.onDisconnect.addListener(() => end({ status: "cancelled" }));
      let latestState = 0;
      service.onMessage.addListener(async (value) => {
        if (ended) return;
        if (["reading", "login_required"].includes(value.status))
          return send(value);
        try {
          // The account check for a previous tab state may finish last.
          const state = job.action === "zhihu-status" ? ++latestState : 0;
          if ((value.status === "ok" || job.action === "zhihu-status") && !(await allowed()))
            return end({ status: "cancelled" });
          if (ended || state !== latestState) return;
          if (job.action === "zhihu-status" && value.status === "zhihu-state") send(value);
          else end(value);
        } catch {
          end({ status: "cancelled" });
        }
      });
      service.postMessage({
        action: job.action,
        userId: job.userId,
        url: job.url,
        itemId: job.itemId,
      });
    } catch {
      end({ status: "unavailable" });
    }
  });
})();
