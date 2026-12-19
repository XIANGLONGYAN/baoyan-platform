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
	if bin == "" {
		t.Fatal("XHS_TEST_BROWSER must point to an isolated test Chromium")
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/redirect":
			http.Redirect(w, r, "/rednote", http.StatusFound)
		case "/domestic":
			w.Write([]byte(`<div class="login-container"><img class="qrcode-img"></div><script>setTimeout(()=>document.querySelector('img').src='data:image/png;base64,fixture',150)</script>`))
		case "/logged":
			w.Write([]byte(`<div class="main-container"><div class="user"><div class="link-wrapper"><div class="channel">账号</div></div></div></div>`))
		default:
			w.Write([]byte(`<main>no login UI</main>`))
		}
	}))
	defer server.Close()
	l := launcher.New().Bin(bin).Headless(true).NoSandbox(true).Leakless(false)
	u, err := l.Launch()
	if err != nil {
		t.Fatal(err)
	}
	defer l.Cleanup()
	b := rod.New().ControlURL(u).MustConnect()
	defer b.MustClose()
	for _, tc := range []struct {
		name, start, fallback, host string
		logged, fail                bool
	}{
		{"regional redirect recovers", "/redirect", "/domestic", "127.0.0.1", false, false},
		{"domestic no fallback", "/domestic", "/empty", "rednote.com", false, false},
		{"already logged in", "/logged", "/empty", "rednote.com", true, false},
		{"no QR explicit failure", "/empty", "/domestic", "rednote.com", false, true},
		{"fallback no QR", "/redirect", "/empty", "127.0.0.1", false, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			page := b.MustPage()
			defer page.MustClose()
			ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
			defer cancel()
			src, logged, err := NewLogin(page).fetchRegionalQrcode(ctx, server.URL+tc.start, server.URL+tc.fallback, tc.host)
			if tc.fail {
				if err == nil || src != "" || logged {
					t.Fatalf("missing QR must fail: %q %v %v", src, logged, err)
				}
				return
			}
			if err != nil || logged != tc.logged || (!logged && src != "data:image/png;base64,fixture") {
				t.Fatalf("unexpected QR state: %q %v %v", src, logged, err)
			}
		})
	}
}

func TestRegionalLoginStatus(t *testing.T) {
	bin := os.Getenv("XHS_TEST_BROWSER")
	if bin == "" {
		t.Fatal("XHS_TEST_BROWSER required")
	}
	l := launcher.New().Bin(bin).Headless(true).NoSandbox(true).Leakless(false)
	u, err := l.Launch()
	if err != nil {
		t.Fatal(err)
	}
	defer l.Cleanup()
	b := rod.New().ControlURL(u).MustConnect()
	defer b.MustClose()
	loggedHTML := `<div class="main-container"><div class="user"><div class="link-wrapper"><div class="channel">账号</div></div></div></div>`
	qrHTML := `<div class="login-container"><img class="qrcode-img" src="fixture"></div>`
	shadow := func(html string) string {
		return `<div id="host"></div><script>document.getElementById('host').attachShadow({mode:'open'}).innerHTML='` + html + `'</script>`
	}
	for _, tc := range []struct {
		name, content, destination string
		regional, logged, fail     bool
	}{
		{"domestic logged in", loggedHTML, "", false, true, false},
		{"regional logged in", loggedHTML, "", true, true, false},
		{"domestic logged out", qrHTML, "", false, false, false},
		{"regional logged out", qrHTML, "", true, false, false},
		{"ancestor display-none QR is unknown", `<div style="display:none">` + qrHTML + `</div>`, "", false, false, true},
		{"ancestor visibility-hidden QR is unknown", `<div style="visibility:hidden">` + qrHTML + `</div>`, "", true, false, true},
		{"hidden channel does not override visible QR", `<div style="display:none">` + loggedHTML + `</div>` + qrHTML, "", true, false, false},
		{"hidden channel alone is unknown", `<div style="visibility:hidden">` + loggedHTML + `</div>`, "", false, false, true},
		{"shadow logged out", shadow(qrHTML), "", false, false, false},
		{"shadow logged in", shadow(loggedHTML), "", false, true, false},
		{"shadow hidden QR is unknown", shadow(`<div style="display:none">` + qrHTML + `</div>`), "", true, false, true},
		{"domestic unknown page", `<main>empty</main>`, "", false, false, true},
		{"regional unknown page", `<main>empty</main>`, "", true, false, true},
		{"regional fallback redirects again", loggedHTML, "https://rednote.com/unavailable", true, false, true},
		{"unexpected landing cannot be logged in", loggedHTML, "https://unrelated.invalid/", true, false, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			page := b.MustPage()
			defer page.MustClose()
			router := page.HijackRequests()
			router.MustAdd("*", func(c *rod.Hijack) {
				address := c.Request.URL()
				redirect := ""
				if tc.regional && address.Host == "www.xiaohongshu.com" && address.Path == "/explore" {
					redirect = "https://rednote.com/"
				}
				if address.Host == "www.xiaohongshu.com" && address.Path == "/ai_chat" {
					redirect = tc.destination
				}
				if redirect != "" {
					c.Response.Payload().ResponseCode = 302
					c.Response.SetHeader("Location", redirect)
					c.Response.SetBody("")
					return
				}
				if address.Host != "www.xiaohongshu.com" {
					c.Response.SetBody(`<main>regional landing</main>`)
					return
				}
				c.Response.SetBody(tc.content)
			})
			go router.Run()
			defer router.MustStop()
			ctx, cancel := context.WithTimeout(context.Background(), 1500*time.Millisecond)
			defer cancel()
			logged, err := NewLogin(page).CheckLoginStatus(ctx)
			if tc.fail {
				if err == nil || logged {
					t.Fatalf("unconfirmed page must be an error: %v %v", logged, err)
				}
				return
			}
			if err != nil || logged != tc.logged {
				t.Fatalf("login result mismatch: %v %v", logged, err)
			}
		})
	}
}

func TestQrcodeContextDoesNotCancelBackgroundScan(t *testing.T) {
	bin := os.Getenv("XHS_TEST_BROWSER")
	if bin == "" {
		t.Fatal("XHS_TEST_BROWSER required")
	}
	l := launcher.New().Bin(bin).Headless(true).NoSandbox(true).Leakless(false)
	u, err := l.Launch()
	if err != nil {
		t.Fatal(err)
	}
	defer l.Cleanup()
	b := rod.New().ControlURL(u).MustConnect()
	defer b.MustClose()
	page := b.MustPage()
	defer page.MustClose()
	router := page.HijackRequests()
	router.MustAdd("*", func(c *rod.Hijack) {
		c.Response.SetBody(`<div class="login-container"><img class="qrcode-img" src="fixture"></div><script>setTimeout(()=>document.body.innerHTML='<div class="main-container"><div class="user"><div class="link-wrapper"><div class="channel">账号</div></div></div></div>',700)</script>`)
	})
	go router.Run()
	defer router.MustStop()
	action := NewLogin(page)
	request, cancel := context.WithCancel(context.Background())
	src, logged, err := action.FetchQrcodeImage(request)
	cancel()
	if err != nil || src != "fixture" || logged {
		t.Fatal("QR fixture failed")
	}
	background, done := context.WithTimeout(context.Background(), 3*time.Second)
	defer done()
	if !action.WaitForLogin(background) {
		t.Fatal("background scan stopped with QR request")
	}
	if _, err := page.Browser().GetCookies(); err != nil {
		t.Fatal("original browser unavailable after scan")
	}
}
