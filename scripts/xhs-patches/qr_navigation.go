package xiaohongshu

import (
	"context"
	"errors"
	"time"

	"github.com/go-rod/rod"
	"github.com/go-rod/rod/lib/cdp"
)

// Observe the current document and the two positive signals in the same
// evaluation. Never return a URL, account name or image to a status check.
func readLoginPage(pp *rod.Page, entry, regionalHost string, needImage bool) (string, string, error) {
	snapshot, err := pp.Eval(loginDOM, entry, regionalHost, needImage)
	if err != nil {
		return "", "", err
	}
	return snapshot.Value.Get("state").Str(), snapshot.Value.Get("src").Str(), nil
}

func (a *LoginAction) fetchRegionalQrcode(ctx context.Context, start, fallback, regionalHost string) (string, bool, error) {
	return a.observeLogin(ctx, start, fallback, regionalHost, true)
}

func (a *LoginAction) checkRegionalLoginStatus(ctx context.Context, start, fallback, regionalHost string) (bool, error) {
	_, logged, err := a.observeLogin(ctx, start, fallback, regionalHost, false)
	return logged, err
}

// Keep one bounded request and one optional domestic hop. An unrelated
// subresource can hold window.load forever, even on a redirect landing.
// The stage codes are the complete public error vocabulary of this path.
func (a *LoginAction) observeLogin(ctx context.Context, start, fallback, regionalHost string, needImage bool) (string, bool, error) {
	ctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	pp := a.page.Context(ctx)
	if err := pp.Navigate(start); err != nil {
		return "", false, errors.New("login_initial_navigation_failed")
	}
	ticker := time.NewTicker(100 * time.Millisecond)
	defer ticker.Stop()
	returned := false
	last := "login_initial_document_timeout"
	var signal, image string
	since := time.Now()
	for {
		state, src, err := readLoginPage(pp, start, regionalHost, needImage)
		if ctx.Err() != nil {
			return "", false, errors.New(last)
		}
		if state != signal || src != image {
			signal, image, since = state, src, time.Now()
		}
		switch {
		case err != nil:
			// The old JS context can disappear during a client-side redirect.
			last = "login_dom_inspection_failed"
			if errors.Is(err, cdp.ErrSessionNotFound) || time.Since(since) >= time.Second {
				return "", false, errors.New(last)
			}
		case state == "regional":
			if returned {
				return "", false, errors.New("login_regional_redirect_repeated")
			}
			returned = true
			if err := pp.Navigate(fallback); err != nil {
				return "", false, errors.New("login_domestic_navigation_failed")
			}
			signal, image = "", ""
			since = time.Now()
			last = "login_domestic_document_timeout"
			continue
		case state == "foreign":
			return "", false, errors.New("login_unexpected_origin")
		case state == "logged" || (state == "qr" && (!needImage || src != "")):
			// A placeholder or account menu can vanish as the application
			// hydrates. Wait for a stable signal, not the page load event.
			if time.Since(since) >= 300*time.Millisecond {
				return src, state == "logged", nil
			}
			last = "login_signal_unstable"
		case state == "ambiguous":
			last = "login_signals_conflict"
		case state == "hidden":
			last = "login_qr_hidden"
		case state == "empty":
			last = "login_qr_source_missing"
		case state == "loading":
			if returned {
				last = "login_domestic_document_timeout"
			} else {
				last = "login_initial_document_timeout"
			}
		case returned:
			last = "login_domestic_dom_timeout"
		default:
			last = "login_initial_dom_timeout"
		}
		select {
		case <-ctx.Done():
			return "", false, errors.New(last)
		case <-ticker.C:
		}
	}
}

// querySelectorAll(".outer .inner") within each open root misses a pair
// spanning two roots. Match the leaf and check its composed ancestors. Never
// enter closed roots or consult the DOM of a foreign landing.
const loginDOM = `(entry, regionalHost, needImage) => {
	const target = new URL(entry);
	const sameHost = host => location.hostname === host || location.hostname === 'www.' + host;
	if (location.href === 'about:blank') return {state:'loading'};
	if (location.protocol !== target.protocol || location.port !== target.port) return {state:'foreign'};
	if (sameHost(regionalHost)) return {state:'regional'};
	if (!sameHost(target.hostname.replace(/^www\./, ''))) return {state:'foreign'};
	if (document.readyState === 'loading') return {state:'loading'};
	const parent = n => n.parentElement || n.getRootNode().host;
	const matches = (leaf, ancestors) => {
		let i = 0;
		for (let p = parent(leaf); p; p = parent(p)) {
			if (!p.matches(ancestors[i])) continue;
			i++;
			if (i === ancestors.length) return true;
		}
		return false;
	};
	const visible = el => {
		if (!Array.from(el.getClientRects()).some(r => r.width > 0 && r.height > 0)) return false;
		for (let node = el; node; node = parent(node)) {
			const style = getComputedStyle(node);
			if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse' || style.opacity === '0') return false;
		}
		return true;
	};
	// A status check needs only a visible marker. Extraction must skip
	// placeholders that the pinned image/png MCP response cannot carry.
	const usable = src => {
		if (!needImage) return !!src.trim();
		const data = src.replace(/^data:image\/png;base64,/, '');
		if (data.length > 750000 || data.length % 4 || /\s/.test(data)) return false;
		try {
			return atob(data).startsWith('\x89PNG\r\n\x1a\n');
		} catch {
			return false;
		}
	};
	let logged = false, seen = false, shown = false, image = null;
	const roots = [document];
	for (const root of roots) {
		for (const n of root.querySelectorAll('*')) {
			if (n.shadowRoot) roots.push(n.shadowRoot);
			if (!logged && n.classList.contains('channel') && matches(n, ['.link-wrapper', '.user', '.main-container']) && visible(n)) logged = true;
			if (!n.classList.contains('qrcode-img') || !matches(n, ['.login-container'])) continue;
			seen = true;
			if (!visible(n)) continue;
			shown = true;
			if (!image && usable(n.getAttribute('src') || '')) image = n;
		}
	}
	if (logged) return {state:shown ? 'ambiguous' : 'logged'};
	if (image) return {state:'qr', src:needImage ? image.getAttribute('src') : ''};
	return {state:shown ? 'empty' : seen ? 'hidden' : 'unknown'};
}`

func (a *LoginAction) WaitForLoginResult(ctx context.Context) string {
	const domestic = "https://www.xiaohongshu.com/login"
	pp := a.page.Context(ctx)
	ticker := time.NewTicker(100 * time.Millisecond)
	defer ticker.Stop()
	var stable, failedSince time.Time
	returned := false
	for {
		if ctx.Err() != nil {
			return "timed_out"
		}
		state, _, err := readLoginPage(pp, domestic, "rednote.com", false)
		if err == nil {
			failedSince = time.Time{}
		}
		switch {
		case err != nil:
			if ctx.Err() != nil {
				return "timed_out"
			}
			if failedSince.IsZero() {
				failedSince = time.Now()
			}
			if errors.Is(err, cdp.ErrSessionNotFound) || time.Since(failedSince) >= time.Second {
				return "detection_failed"
			}
			stable = time.Time{}
		case state == "regional":
			if returned || pp.Navigate(domestic) != nil {
				if ctx.Err() != nil {
					return "timed_out"
				}
				return "detection_failed"
			}
			returned = true
			stable = time.Time{}
		case state == "foreign":
			return "detection_failed"
		case state == "logged":
			if stable.IsZero() {
				stable = time.Now()
			}
			if time.Since(stable) >= 500*time.Millisecond {
				return "detected"
			}
		default:
			stable = time.Time{}
		}
		select {
		case <-ctx.Done():
			return "timed_out"
		case <-ticker.C:
		}
	}
}
