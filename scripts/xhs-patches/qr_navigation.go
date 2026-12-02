package xiaohongshu

import (
	"context"
	"fmt"
	"net/url"
	"time"
)

// Only an observed regional redirect selects the alternative domestic entry.
// No cookies or browser contexts are changed by this compatibility path.
func (a *LoginAction) fetchRegionalQrcode(ctx context.Context, start, fallback, regionalHost string) (string, bool, error) {
	ctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	pp := a.page.Context(ctx)
	if err := pp.Navigate(start); err != nil {
		return "", false, fmt.Errorf("qrcode initial navigation failed")
	}
	if err := pp.WaitLoad(); err != nil {
		return "", false, fmt.Errorf("qrcode initial load failed")
	}
	info, err := pp.Info()
	if err != nil {
		return "", false, fmt.Errorf("qrcode landing inspection failed")
	}
	landing, err := url.Parse(info.URL)
	if err != nil {
		return "", false, fmt.Errorf("qrcode landing URL invalid")
	}
	if landing.Hostname() == regionalHost || landing.Hostname() == "www."+regionalHost {
		if err := pp.Navigate(fallback); err != nil {
			return "", false, fmt.Errorf("qrcode domestic navigation failed")
		}
		if err := pp.WaitLoad(); err != nil {
			return "", false, fmt.Errorf("qrcode domestic load failed")
		}
	}
	ticker := time.NewTicker(100 * time.Millisecond)
	defer ticker.Stop()
	for {
		state, err := pp.Eval(`() => {
			if (document.querySelector('.main-container .user .link-wrapper .channel')) return {logged:true, src:''};
			const image = document.querySelector('.login-container .qrcode-img');
			return {logged:false, src:image ? (image.getAttribute('src') || '') : ''};
		}`)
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
