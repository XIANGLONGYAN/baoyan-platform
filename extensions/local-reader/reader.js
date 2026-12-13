// These functions are also serialized by chrome.scripting; keep their inputs explicit.
export function identify(raw) {
  let u;
  try {
    u = new URL(raw);
  } catch {
    return null;
  }
  if (u.protocol !== "https:" || u.port || u.username || u.password)
    return null;
  const p = u.pathname.replace(/\/$/, "");
  const host = u.hostname;
  let m;
  if (host === "mp.weixin.qq.com") {
    if ((m = p.match(/^\/s\/([A-Za-z0-9_-]+)$/))) return "wechat:slug:" + m[1];
    if (u.pathname === "/s") {
      // Match wechat.link_key. A literal plus belongs to the publisher ID.
      const params = new URLSearchParams(u.search.replace(/\+/g, "%2B"));
      const valid = (name, pattern) =>
        params.getAll(name).length === 1 && pattern.test(params.get(name));
      if (
        valid("__biz", /^[a-zA-Z0-9_+/=-]{1,80}$/) &&
        valid("mid", /^\d{1,20}$/) &&
        valid("idx", /^\d{1,4}$/)
      )
        return "wechat:msg:" + ["__biz", "mid", "idx"].map((name) => params.get(name)).join(":");
    }
  }
  if (host === "www.zhihu.com" || host === "zhihu.com") {
    if ((m = p.match(/^\/question\/(\d+)\/answer\/(\d+)$/)))
      return "zhihu:answer:" + m[1] + ":" + m[2];
    if ((m = p.match(/^\/question\/(\d+)$/))) return "zhihu:question:" + m[1];
  }
  if (host === "zhuanlan.zhihu.com" && (m = p.match(/^\/p\/(\d+)$/)))
    return "zhihu:article:" + m[1];
  if (
    [
      "www.xiaohongshu.com",
      "xiaohongshu.com",
      "www.rednote.com",
      "rednote.com",
    ].includes(host) &&
    (m = p.match(/^\/(?:explore|discovery\/item)\/([a-fA-F0-9]{24})$/))
  )
    return "xhs:note:" + m[1].toLowerCase();
  return null;
}

export function inspectPage(expected, wantedUrl, observedUrl, sameArticle) {
  const here = location.href;
  const wanted = new URL(wantedUrl);
  if (here !== observedUrl) return { status: "pending" };
  if (document.readyState === "loading") return { status: "pending" };
  if (
    location.hostname !== wanted.hostname &&
    !(
      expected.startsWith("zhihu:") &&
      ["zhihu.com", "www.zhihu.com"].includes(wanted.hostname) &&
      ["zhihu.com", "www.zhihu.com"].includes(location.hostname) &&
      sameArticle
    ) &&
    !(
      expected.startsWith("zhihu:") &&
      location.hostname === "www.zhihu.com" &&
      /^\/(?:signin|account\/unhuman)(\/|$)/.test(location.pathname)
    ) &&
    !(
      expected.startsWith("xhs:note:") &&
      /^(www\.)?(xiaohongshu|rednote)\.com$/.test(location.hostname)
    )
  )
    return { status: "unavailable" };
  const visible = (el) =>
    !!el &&
    el.getClientRects().length > 0 &&
    (typeof el.checkVisibility !== "function" ||
      el.checkVisibility({ opacityProperty: true, visibilityProperty: true }));
  const elements = (scope, selector) =>
    [...scope.querySelectorAll(selector)].filter(visible);
  const loginSelector =
    "#js_verify,.SignFlow,.SignFlowModal,.LoginModal,.login-container,.login-modal,#captcha,.captcha-container,.verify-dialog";
  if (
    elements(document, loginSelector).length ||
    (location.hostname === "www.zhihu.com" &&
      /^\/(?:signin|account\/unhuman)(\/|$)/.test(location.pathname)) ||
    (location.hostname === "mp.weixin.qq.com" &&
      location.pathname === "/mp/wappoc_appmsgcaptcha")
  )
    return { status: "login_required" };
  // The URL can change as an SPA mounts; the caller also verifies the returned URL after extraction.
  if (!sameArticle) return { status: "unavailable" };
  const [platform, type, id, answer] = expected.split(":");
  if (platform === "zhihu") {
    const matchesPage = (raw) => {
      try {
        const url = new URL(raw, here);
        const path = url.pathname.replace(/\/$/, "");
        if (url.protocol !== "https:" || url.port || url.username || url.password)
          return false;
        if (type === "article")
          return url.hostname === "zhuanlan.zhihu.com" && path === "/p/" + id;
        const expectedPath = "/question/" + id +
          (type === "answer" ? "/answer/" + answer : "");
        return ["www.zhihu.com", "zhihu.com"].includes(url.hostname) &&
          (path === expectedPath || (type === "answer" && path === "/question/" + id));
      } catch {
        return false;
      }
    };
    const metadata = document.querySelectorAll('head link[rel="canonical"], head meta[property="og:url"]');
    for (const marker of metadata) {
      const raw = marker.getAttribute("content") || marker.getAttribute("href");
      if (raw && !matchesPage(raw)) return { status: "unavailable" };
    }
  }
  let roots = [];
  if (platform === "wechat") roots = elements(document, "#js_content");
  if (platform === "xhs") {
    roots = elements(
      document,
      "#noteContainer #detail-desc, .note-detail-mask #detail-desc, #noteContainer .note-content .desc",
    );
    const meta = document.querySelector(
      'meta[property="og:url"],link[rel="canonical"]',
    );
    const href = meta?.getAttribute("content") || meta?.getAttribute("href");
    const linkedId = href?.match(
      /\/(?:explore|discovery\/item)\/([a-fA-F0-9]{24})(?:[/?#]|$)/,
    )?.[1];
    const domId = roots[0]
      ?.closest("[data-note-id]")
      ?.getAttribute("data-note-id");
    if ([linkedId, domId].some((value) => value && value.toLowerCase() !== id))
      return { status: "unavailable" };
  }
  if (type === "article")
    roots = elements(
      document,
      "article .Post-RichTextContainer, .Post-RichTextContainer, article .Post-RichText",
    );
  if (type === "question")
    roots = elements(document, ".QuestionHeader-detail .RichText");
  if (type === "answer") {
    // Pages may render many AnswerItems. Match the row's own ID or its permanent URL.
    let conflictingIdentity = false;
    const owners = elements(document, ".AnswerItem").filter((el) => {
      const ids = new Set();
      const attributeId = el.getAttribute("data-answer-id");
      if (attributeId) ids.add(attributeId);
      const answerId = el.getAttribute("data-zop") || "";
      try {
        const value = JSON.parse(answerId);
        if (
          typeof value.itemId === "string" ||
          Number.isSafeInteger(value.itemId)
        )
          ids.add(String(value.itemId));
      } catch {
        /* Older layouts expose only itemprop=url. */
      }
      for (const link of el.querySelectorAll('[itemprop="url"]')) {
        if (link.closest(".AnswerItem") !== el) continue;
        const href = link.getAttribute("content") || link.getAttribute("href");
        if (!href) continue;
        try {
          const target = new URL(href, location.href);
          ids.add(
            target.origin === location.origin &&
            target.pathname.replace(/\/$/, "") === "/question/" + id + "/answer/" + answer
              ? answer : null,
          );
        } catch {
          ids.add(null);
        }
      }
      if (!ids.has(answer)) return false;
      if (ids.size === 1) return true;
      conflictingIdentity = true;
      return false;
    });
    if (conflictingIdentity) return { status: "unavailable" };
    if (owners.length === 1)
      roots = elements(owners[0], ".RichContent-inner > .RichText").filter(
        (e) => e.closest(".AnswerItem") === owners[0],
      );
  }
  // An empty or collapsed root is not a complete article. Never expand controls on behalf of the user.
  roots = roots.filter(
    (e) => !roots.some((other) => other !== e && e.contains(other)),
  );
  if (roots.length !== 1) return { status: "pending" };
  const root = roots[0];
  if (
    root.closest(
      '.is-collapsed,.RichContent--collapsed,[aria-expanded="false"]',
    ) ||
    elements(
      root.parentElement,
      ".ContentItem-expandButton,.RichContent-expandButton",
    ).length
  )
    return { status: "unavailable" };
  for (let el = root; el && el !== document.body; el = el.parentElement) {
    const css = getComputedStyle(el);
    if (
      (["hidden", "clip"].includes(css.overflowY) &&
        el.scrollHeight > el.clientHeight + 2) ||
      (parseInt(css.webkitLineClamp) > 0 &&
        el.scrollHeight > el.clientHeight + 2)
    )
      return { status: "unavailable" };
  }
  // innerText already excludes display:none; opacity, inert and aria-hidden can still contain gated text.
  if (
    [...root.querySelectorAll("*")].some(
      (el) =>
        el.getClientRects().length &&
        el.textContent.trim() &&
        (!visible(el) || el.closest('[inert],[aria-hidden="true"]')),
    )
  )
    return { status: "unavailable" };
  const text = root.innerText.trim();
  if (!text) return { status: "unavailable" };
  let end = 0;
  let points = 0;
  for (const point of text) {
    if (++points > 40000) break;
    end += point.length;
  }
  return {
    status: "ok",
    text: text.slice(0, end),
    url: here,
    truncated: end < text.length,
  };
}

export function inspectZhihuLogin() {
  // Return only a status from the official top-level page.
  if (location.origin !== "https://www.zhihu.com" || !["/", "/signin"].includes(location.pathname))
    return "unknown";
  const visible = (element) => !!element && element.getClientRects().length > 0 &&
    getComputedStyle(element).visibility === "visible";
  const shown = selector => Array.from(document.querySelectorAll(selector)).some(visible);
  const profile = shown(".AppHeader-profile .Avatar, .AppHeader-profile button");
  const login = shown(".SignFlow, .SignContainer, .SignFlowModal, .AppHeader-login");
  // The old header can remain visible underneath a sign-in prompt.
  if (login) return profile ? "unknown" : "not_logged_in";
  if (profile) return "logged_in";
  return "unknown";
}
