package xiaohongshu

import (
	"context"
	"fmt"
	"net/url"
	"time"

	"github.com/go-rod/rod"
)

// Only an observed regional redirect selects the alternative domestic entry.
// No cookies or browser contexts are changed by this compatibility path.
func (a *LoginAction) fetchRegionalQrcode(ctx context.Context, start, fallback, regionalHost string) (string, bool, error) {
	ctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	pp := a.page.Context(ctx)
	if err := navigateRegionalLogin(pp, start, fallback, regionalHost); err != nil {
		return "", false, err
	}
	ticker := time.NewTicker(100 * time.Millisecond)
	defer ticker.Stop()
	for {
		state, err := pp.Eval(loginDOM)
		if err != nil {
			return "", false, fmt.Errorf("qrcode DOM inspection failed")
		}
		if state.Value.Get("logged").Bool() {
			return "", true, nil
		}
		if src := state.Value.Get("src").Str(); src != "" {
			return src, false, nil
		}
		select {
		case <-ctx.Done():
			return "", false, fmt.Errorf("qrcode DOM unavailable before deadline")
		case <-ticker.C:
		}
	}
}

// The same navigation policy is used for QR extraction and fresh login checks.
func navigateRegionalLogin(pp *rod.Page, start, fallback, regionalHost string) error {
	if err := pp.Navigate(start); err != nil {
		return fmt.Errorf("login initial navigation failed")
	}
	if err := pp.WaitLoad(); err != nil {
		return fmt.Errorf("login initial load failed")
	}
	info, err := pp.Info()
	if err != nil {
		return fmt.Errorf("login landing inspection failed")
	}
	landing, err := url.Parse(info.URL)
	if err != nil {
		return fmt.Errorf("login landing URL invalid")
	}
	if landing.Hostname() == regionalHost || landing.Hostname() == "www."+regionalHost {
		if err := pp.Navigate(fallback); err != nil {
			return fmt.Errorf("login domestic navigation failed")
		}
		if err := pp.WaitLoad(); err != nil {
			return fmt.Errorf("login domestic load failed")
		}
		info, err = pp.Info()
		if err != nil {
			return fmt.Errorf("login domestic inspection failed")
		}
		landing, err = url.Parse(info.URL)
		if err != nil {
			return fmt.Errorf("login domestic URL invalid")
		}
	}
	expected, err := url.Parse(start)
	if err != nil {
		return fmt.Errorf("login entry URL invalid")
	}
	host, want := landing.Hostname(), expected.Hostname()
	if host != want && host != "www."+want && "www."+host != want {
		return fmt.Errorf("login domestic page unavailable")
	}
	return nil
}

func (a *LoginAction) checkRegionalLoginStatus(ctx context.Context, start, fallback, regionalHost string) (bool, error) {
	_, logged, err := a.fetchRegionalQrcode(ctx, start, fallback, regionalHost)
	if err != nil {
		return false, fmt.Errorf("login status could not be determined")
	}
	return logged, nil
}

const loginDOM = `() => {
			const visible = element => {
				if (!element || !Array.from(element.getClientRects()).some(r => r.width > 0 && r.height > 0)) return false;
				for (let node = element; node; node = node.parentElement || (node.getRootNode && node.getRootNode().host)) {
					const style = getComputedStyle(node);
					if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse' || style.opacity === '0') return false;
				}
				return true;
			};
			const deepAll = (root, selector) => {
				let found = Array.from(root.querySelectorAll(selector));
				for (const element of root.querySelectorAll('*')) {
					if (element.shadowRoot) found = found.concat(deepAll(element.shadowRoot, selector));
				}
				return found;
			};
			if (deepAll(document, '.main-container .user .link-wrapper .channel').some(visible)) return {logged:true, src:''};
			const image = deepAll(document, '.login-container .qrcode-img').find(visible);
			return {logged:false, src:image ? (image.getAttribute('src') || '') : ''};
		}`

func (a *LoginAction) WaitForLoginResult(ctx context.Context) string {
	pp := a.page.Context(ctx)
	ticker := time.NewTicker(100 * time.Millisecond)
	defer ticker.Stop()
	var stable time.Time
	returned := false
	for {
		if ctx.Err() != nil {
			return "timed_out"
		}
		info, err := pp.Info()
		if err != nil {
			if ctx.Err() != nil {
				return "timed_out"
			}
			return "detection_failed"
		}
		u, err := url.Parse(info.URL)
		if err != nil {
			return "detection_failed"
		}
		if u.Hostname() == "rednote.com" || u.Hostname() == "www.rednote.com" {
			if returned {
				return "detection_failed"
			}
			returned = true
			if err := navigateRegionalLogin(pp, "https://www.xiaohongshu.com/ai_chat", "https://www.xiaohongshu.com/ai_chat", "rednote.com"); err != nil {
				if ctx.Err() != nil {
					return "timed_out"
				}
				return "detection_failed"
			}
			stable = time.Time{}
		} else if u.Hostname() != "www.xiaohongshu.com" && u.Hostname() != "xiaohongshu.com" {
			return "detection_failed"
		}
		state, err := pp.Eval(loginDOM)
		if err == nil && state.Value.Get("logged").Bool() {
			if stable.IsZero() {
				stable = time.Now()
			}
			if time.Since(stable) >= 500*time.Millisecond {
				return "detected"
			}
		} else {
			stable = time.Time{}
		}
		select {
		case <-ctx.Done():
			return "timed_out"
		case <-ticker.C:
		}
	}
}
