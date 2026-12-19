package xiaohongshu

import (
	"context"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/go-rod/rod"
	"github.com/go-rod/rod/lib/launcher"
)

// A one-pixel test image. It contains no platform or login information.
const pixelPNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
const pixelData = "data:image/png;base64," + pixelPNG

// Fixture pages share a browser across cases. Fail the case explicitly if
// Chromium does not finish closing a page after the observation returned.
func closeFixture(t *testing.T, page *rod.Page) {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	if err := page.Context(ctx).Close(); err != nil || ctx.Err() != nil {
		t.Errorf("fixture page did not close: err=%v, context=%v", err, ctx.Err())
	}
}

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
			http.Redirect(w, r, "http://"+strings.Replace(r.Host, "127.0.0.1", "localhost", 1)+"/rednote", http.StatusFound)
		case "/domestic":
			w.Write([]byte(`<div class="login-container"><img class="qrcode-img"></div><script>setTimeout(()=>document.querySelector('img').src='` + pixelData + `',150)</script>`))
		case "/changing":
			w.Write([]byte(`<div class="login-container"><img class="qrcode-img" width="24" height="24" src="placeholder"></div><script>setTimeout(()=>document.querySelector('img').src='` + pixelData + `',600)</script>`))
		case "/multiple":
			w.Write([]byte(`<div class="login-container"><img class="qrcode-img" width="24" height="24" src="placeholder"><img class="qrcode-img" src="` + pixelData + `"></div>`))
		case "/raw":
			w.Write([]byte(`<div class="login-container"><img class="qrcode-img" width="24" height="24" src="` + pixelPNG + `"></div>`))
		case "/invalid":
			w.Write([]byte(`<div class="login-container"><img class="qrcode-img" width="24" height="24" src="data:image/png;base64,iVBORw0KGgo!"></div>`))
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
		{"regional redirect recovers", "/redirect", "/domestic", "localhost", false, false},
		{"domestic no fallback", "/domestic", "/empty", "rednote.com", false, false},
		{"changing image settles", "/changing", "/empty", "rednote.com", false, false},
		{"placeholder before real image", "/multiple", "/empty", "rednote.com", false, false},
		{"raw PNG payload", "/raw", "/empty", "rednote.com", false, false},
		{"invalid image data", "/invalid", "/empty", "rednote.com", false, true},
		{"already logged in", "/logged", "/empty", "rednote.com", true, false},
		{"no QR explicit failure", "/empty", "/domestic", "rednote.com", false, true},
		{"fallback no QR", "/redirect", "/empty", "localhost", false, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			page := b.MustPage()
			defer closeFixture(t, page)
			ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
			defer cancel()
			src, logged, err := NewLogin(page).fetchRegionalQrcode(ctx, server.URL+tc.start, server.URL+tc.fallback, tc.host)
			if tc.fail {
				if err == nil || src != "" || logged {
					t.Fatal("missing or invalid QR must fail")
				}
				return
			}
			if err != nil || logged != tc.logged || (!logged && strings.TrimPrefix(src, "data:image/png;base64,") != pixelPNG) {
				t.Fatalf("unexpected QR state: logged=%v err=%v", logged, err)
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
			defer closeFixture(t, page)
			router := page.HijackRequests()
			router.MustAdd("*", func(c *rod.Hijack) {
				address := c.Request.URL()
				redirect := ""
				if tc.regional && address.Host == "www.xiaohongshu.com" && address.Path == "/explore" {
					redirect = "https://rednote.com/"
				}
				if address.Host == "www.xiaohongshu.com" && address.Path == "/login" {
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
	testLoginTransitions(t, b)
	t.Run("closed page stops scan", func(t *testing.T) {
		page := b.MustPage()
		closeFixture(t, page)
		ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		defer cancel()
		if got := NewLogin(page).WaitForLoginResult(ctx); got != "detection_failed" {
			t.Fatalf("closed page: %s", got)
		}
	})
}

// Exercise the production entry paths on one page with every request
// intercepted. An unbounded subresource must not decide browser health.
func testLoginTransitions(t *testing.T, b *rod.Browser) {
	const img = `<img class="qrcode-img" width="24" height="24" src="fixture">`
	const qr = `<div class="login-container">` + img + `</div>`
	const logged = `<div class="main-container"><div class="user"><div class="link-wrapper"><div class="channel">fixture</div></div></div></div>`
	const slow = `<img src="/unrelated">`
	const forward = `<main>waiting</main><script>setTimeout(()=>location.replace('https://www.rednote.com/'),150)</script>`
	const foreign = `<main>waiting</main><script>setTimeout(()=>location.replace('https://unrelated.invalid/'),150)</script>`
	const split = `<div class="login-container"><div id="host"></div></div><script>document.querySelector("#host").attachShadow({mode:"open"}).innerHTML='` + img + `'</script>`
	const splitLogin = `<div class="main-container"><div class="user" id="host"></div></div><script>document.querySelector("#host").attachShadow({mode:"open"}).innerHTML='<div class="link-wrapper"><div class="channel">fixture</div></div>'</script>`
	const blank = `<div class="login-container"><img class="qrcode-img" width="24" height="24" src=" "></div>`

	for _, tc := range []struct {
		name, start, regional, domestic string
		hops                            int32
		logged                          bool
		stage                           string
	}{
		{"slow regional asset", "", slow, qr, 1, false, ""},
		{"slow domestic asset", "", "", qr + slow, 1, false, ""},
		{"slow logged-in page", "", "", logged + slow, 1, true, ""},
		{"late regional navigation", forward, "", qr, 1, false, ""},
		{"temporary account before redirect", logged + forward, "", qr, 1, false, ""},
		{"temporary QR before redirect", qr + forward, "", logged, 1, true, ""},
		{"temporary account before foreign page", logged + foreign, "", "", 0, false, "login_unexpected_origin"},
		{"late foreign page cannot assert login", foreign, "", "", 0, false, "login_unexpected_origin"},
		{"cross-root QR", "", "", split, 1, false, ""},
		{"cross-root account", "", "", splitLogin, 1, true, ""},
		{"placeholder before QR", "", "", blank + qr, 1, false, ""},
		{"QR placeholder only", "", "", blank, 1, false, "login_qr_source_missing"},
		{"hidden host", "", "", `<div style="opacity:0">` + split + `</div>`, 1, false, "login_qr_hidden"},
		{"conflicting signals", "", "", qr + logged, 1, false, "login_signals_conflict"},
		{"closed root remains unknown", "", "", strings.Replace(split, `"open"`, `"closed"`, 1), 1, false, "login_domestic_dom_timeout"},
		{"verification alone is unknown", "<main>verification</main>", "", "", 0, false, "login_initial_dom_timeout"},
		{"no regional loop", "", "", forward, 1, false, "login_regional_redirect_repeated"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			page := b.MustPage()
			defer closeFixture(t, page)
			var hops atomic.Int32
			stop := make(chan struct{})
			router := page.HijackRequests()
			router.MustAdd("*", func(c *rod.Hijack) {
				u := c.Request.URL()
				c.Response.SetHeader("Content-Type", "text/html; charset=utf-8")
				switch {
				case u.Path == "/unrelated":
					<-stop
					c.Response.SetBody("")
				case u.Host == "unrelated.invalid":
					c.Response.SetBody(logged)
				case u.Host == "www.rednote.com":
					c.Response.SetBody(tc.regional)
				case u.Path == "/explore" && tc.start == "":
					c.Response.Payload().ResponseCode = 302
					c.Response.SetHeader("Location", "https://www.rednote.com/")
					c.Response.SetBody("")
				case u.Path == "/explore":
					c.Response.SetBody(tc.start)
				case u.Path == "/login":
					hops.Add(1)
					c.Response.SetBody(tc.domestic)
				default:
					c.Response.SetBody("")
				}
			})
			go router.Run()
			defer router.MustStop()
			defer close(stop)
			ctx, cancel := context.WithTimeout(context.Background(), 1800*time.Millisecond)
			defer cancel()
			ok, err := NewLogin(page).CheckLoginStatus(ctx)
			stage := ""
			if err != nil {
				stage = err.Error()
			}
			if stage != tc.stage || ok != tc.logged || hops.Load() != tc.hops {
				t.Fatalf("stage=%q logged=%v domestic hops=%d", stage, ok, hops.Load())
			}
			if stage == "" && !ok {
				kind, src, err := readLoginPage(page, "https://www.xiaohongshu.com/explore", "rednote.com", false)
				if err != nil || kind != "qr" || src != "" {
					t.Fatal("status check should see a QR marker without extracting its image")
				}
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
	defer closeFixture(t, page)
	router := page.HijackRequests()
	router.MustAdd("*", func(c *rod.Hijack) {
		c.Response.SetBody(`<div class="login-container"><img class="qrcode-img" src="` + pixelData + `"></div><script>setTimeout(()=>document.body.innerHTML='<div class="main-container"><div class="user"><div class="link-wrapper"><div class="channel">账号</div></div></div></div>',700)</script>`)
	})
	go router.Run()
	defer router.MustStop()
	action := NewLogin(page)
	request, cancel := context.WithCancel(context.Background())
	src, logged, err := action.FetchQrcodeImage(request)
	cancel()
	if err != nil || src != pixelData || logged {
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
