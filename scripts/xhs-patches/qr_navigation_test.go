package xiaohongshu

import (
	"context"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"
	"time"

	"github.com/go-rod/rod"
	"github.com/go-rod/rod/lib/launcher"
)

// A private fresh browser and local HTTP fixtures exercise the actual Rod/DOM
// path, including delayed QR src and regional navigation. No platform requests.
func TestRegionalQrcode(t *testing.T) {
	bin := os.Getenv("XHS_TEST_BROWSER")
	if bin == "" { t.Fatal("XHS_TEST_BROWSER must point to an isolated test Chromium") }
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/redirect": http.Redirect(w, r, "/rednote", http.StatusFound)
		case "/domestic": w.Write([]byte(`<div class="login-container"><img class="qrcode-img"></div><script>setTimeout(()=>document.querySelector('img').src='data:image/png;base64,fixture',150)</script>`))
		case "/logged": w.Write([]byte(`<div class="main-container"><div class="user"><div class="link-wrapper"><div class="channel"></div></div></div></div>`))
		default: w.Write([]byte(`<main>no login UI</main>`))
		}
	}))
	defer server.Close()
	l := launcher.New().Bin(bin).Headless(true).NoSandbox(true).Leakless(false)
	u, err := l.Launch(); if err != nil { t.Fatal(err) }; defer l.Cleanup()
	b := rod.New().ControlURL(u).MustConnect(); defer b.MustClose()
	for _, tc := range []struct{name, start, fallback, host string; logged, fail bool}{
		{"regional redirect recovers", "/redirect", "/domestic", "127.0.0.1", false, false},
		{"domestic no fallback", "/domestic", "/empty", "rednote.com", false, false},
		{"already logged in", "/logged", "/empty", "rednote.com", true, false},
		{"no QR explicit failure", "/empty", "/domestic", "rednote.com", false, true},
		{"fallback no QR", "/redirect", "/empty", "127.0.0.1", false, true},
	} {
		t.Run(tc.name,func(t *testing.T){
			page := b.MustPage(); defer page.MustClose()
			ctx, cancel := context.WithTimeout(context.Background(),2*time.Second); defer cancel()
			src, logged, err := NewLogin(page).fetchRegionalQrcode(ctx,server.URL+tc.start,server.URL+tc.fallback,tc.host)
			if tc.fail { if err==nil || src!="" || logged {t.Fatalf("missing QR must fail: %q %v %v",src,logged,err)};return }
			if err!=nil || logged!=tc.logged || (!logged && src!="data:image/png;base64,fixture") {t.Fatalf("unexpected QR state: %q %v %v",src,logged,err)}
		})
	}
}
