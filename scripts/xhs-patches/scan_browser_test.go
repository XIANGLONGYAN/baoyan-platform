package main

import (
	"context"
	"encoding/json"
	"github.com/go-rod/rod"
	"github.com/go-rod/rod/lib/launcher"
	"github.com/go-rod/rod/lib/proto"
	"github.com/xpzouying/xiaohongshu-mcp/cookies"
	"github.com/xpzouying/xiaohongshu-mcp/xiaohongshu"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestScanSaveFreshBrowserCheck(t *testing.T) {
	const pixel = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
	bin := os.Getenv("XHS_TEST_BROWSER")
	if bin == "" {
		t.Skip("isolated Chromium required")
	}
	resetScan(t)
	path := filepath.Join(t.TempDir(), "cookies.json")
	t.Setenv("COOKIES_PATH", path)
	open := func() *rod.Browser {
		l := launcher.New().Bin(bin).Headless(true).NoSandbox(true).Leakless(false)
		u, e := l.Launch()
		if e != nil {
			t.Fatal(e)
		}
		t.Cleanup(l.Cleanup)
		b := rod.New().ControlURL(u).MustConnect()
		t.Cleanup(func() { b.MustClose() })
		return b
	}
	intercept := func(page *rod.Page) {
		r := page.HijackRequests()
		r.MustAdd("*", func(c *rod.Hijack) {
			url := c.Request.URL()
			if url.Host == "www.xiaohongshu.com" && url.Path == "/explore" {
				c.Response.Payload().ResponseCode = 302
				c.Response.SetHeader("Location", "https://rednote.com/")
				c.Response.SetBody("")
				return
			}
			if url.Host == "www.xiaohongshu.com" && url.Path == "/login" {
				if strings.Contains(c.Request.Req().Header.Get("Cookie"), "fixture_login=1") {
					c.Response.SetBody(`<div class="main-container"><div class="user"><div class="link-wrapper"><div class="channel">fixture</div></div></div></div>`)
				} else {
					c.Response.SetBody(`<div class="login-container"><img class="qrcode-img" src="` + pixel + `"></div>`)
				}
				return
			}
			c.Response.SetBody(`<main>regional</main>`)
		})
		go r.Run()
		t.Cleanup(func() { r.MustStop() })
	}
	b := open()
	page := b.MustPage()
	intercept(page)
	action := xiaohongshu.NewLogin(page)
	ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	src, logged, e := action.FetchQrcodeImage(ctx)
	if e != nil || logged || src != pixel {
		t.Fatal("QR failed", e)
	}
	if e := b.SetCookies([]*proto.NetworkCookieParam{{Name: "fixture_login", Value: "1", Domain: "www.xiaohongshu.com", Path: "/", Secure: true}}); e != nil {
		t.Fatal(e)
	}
	page.MustNavigate("https://rednote.com/").MustWaitLoad()
	t.Log("fixture landing", page.MustInfo().URL)
	s := &XiaohongshuService{}
	seq := s.logins.start(func() {})
	id := randomScanID()
	emitScan(id, "waiting", "wait_started")
	s.observeScan(ctx, seq, id, action.WaitForLoginResult, func() error { return saveCookies(page) })
	j := readScan(t)
	if j.Events[len(j.Events)-1].Stage != "saved" {
		t.Fatal(j)
	}
	raw, e := cookies.NewLoadCookie(path).LoadCookies()
	if e != nil {
		t.Fatal(e)
	}
	var stored []*proto.NetworkCookie
	if json.Unmarshal(raw, &stored) != nil {
		t.Fatal("saved cookies unreadable")
	}
	params := []*proto.NetworkCookieParam{}
	for _, c := range stored {
		params = append(params, &proto.NetworkCookieParam{Name: c.Name, Value: c.Value, Domain: c.Domain, Path: c.Path, Secure: c.Secure})
	}
	fresh := open()
	if fresh.SetCookies(params) != nil {
		t.Fatal("restore failed")
	}
	next := fresh.MustPage()
	intercept(next)
	logged, e = xiaohongshu.NewLogin(next).CheckLoginStatus(ctx)
	if e != nil || !logged {
		t.Fatal("fresh browser did not confirm saved session", e)
	}
}
