package main

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"runtime"
	"strings"
	"testing"
	"time"
)

func TestScanStatusResourceFailureWithholdsPanic(t *testing.T) {
	for _, stage := range []string{browserStartFailed, pageOpenFailed} {
		value, err := loginResource(func() int { panic("synthetic private marker") }, stage)
		if value != 0 || err == nil || err.Error() != stage {
			t.Fatal("login initialization did not return the fixed stage")
		}
	}
}

func TestScanBrowserStartupFailureReachesMCP(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("exercise Linux user cache resolution")
	}
	resetScan(t)
	// No cache directory means EnsureBrowser fails before any download.
	t.Setenv("XDG_CACHE_HOME", "")
	t.Setenv("HOME", "")
	server := &AppServer{xiaohongshuService: NewXiaohongshuService()}
	result := server.handleCheckLoginStatus(t.Context())
	if !result.IsError || len(result.Content) != 1 || result.Content[0].Type != "text" ||
		result.Content[0].Text != "检查登录状态失败: login_browser_start_failed" {
		t.Fatal("unexpected login status MCP error")
	}
}

func resetScan(t *testing.T) {
	t.Helper()
	t.Chdir(t.TempDir())
	t.Setenv("XHS_SCAN_INSTANCE_ID", strings.Repeat("a", 32))
	scanEvents.instance = ""
	scanEvents.current = ""
	scanEvents.events = nil
}
func readScan(t *testing.T) scanJournal {
	t.Helper()
	b, e := os.ReadFile(".xhs-scan-events/events.json")
	if e != nil {
		t.Fatal(e)
	}
	var j scanJournal
	if json.Unmarshal(b, &j) != nil {
		t.Fatal("json")
	}
	return j
}
func TestScanTerminal(t *testing.T) {
	for _, tc := range []struct {
		name, outcome, want string
		fail, replace       bool
	}{{"saved", "detected", "saved", false, false}, {"save failure", "detected", "save_failed", true, false}, {"detection failure", "detection_failed", "detection_failed", false, false}, {"timeout", "timed_out", "timed_out", false, false}, {"replacement", "detected", "replaced", false, true}} {
		t.Run(tc.name, func(t *testing.T) {
			resetScan(t)
			s := &XiaohongshuService{}
			seq := s.logins.start(func() {})
			id := randomScanID()
			emitScan(id, "waiting", "wait_started")
			if tc.replace {
				s.logins.start(func() {})
			}
			writes := 0
			s.observeScan(context.Background(), seq, id, func(context.Context) string { return tc.outcome }, func() error {
				writes++
				if tc.fail {
					return errors.New("SECRET cookie URL owner")
				}
				return nil
			})
			j := readScan(t)
			if j.Events[len(j.Events)-1].Stage != tc.want {
				t.Fatal(j)
			}
			if (tc.replace || tc.outcome != "detected") && writes != 0 {
				t.Fatal("unexpected save")
			}
			b, _ := os.ReadFile(".xhs-scan-events/events.json")
			if strings.Contains(string(b), "SECRET") {
				t.Fatal("leak")
			}
		})
	}
}
func TestScanSaveSerializesReplacement(t *testing.T) {
	resetScan(t)
	s := &XiaohongshuService{}
	seq := s.logins.start(func() {})
	entered, release, done := make(chan struct{}), make(chan struct{}), make(chan struct{})
	go func() {
		s.observeScan(context.Background(), seq, randomScanID(), func(context.Context) string { return "detected" }, func() error { close(entered); <-release; return nil })
		close(done)
	}()
	<-entered
	started := make(chan struct{})
	go func() { s.logins.start(func() {}); close(started) }()
	select {
	case <-started:
		t.Fatal("replacement bypassed save lock")
	case <-time.After(20 * time.Millisecond):
	}
	close(release)
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("save deadlock")
	}
	select {
	case <-started:
	case <-time.After(time.Second):
		t.Fatal("start deadlock")
	}
}
func TestScanJournalBoundsIdentityPermissions(t *testing.T) {
	resetScan(t)
	for i := 0; i < 40; i++ {
		emitScan(randomScanID(), "waiting", "wait_started")
	}
	j := readScan(t)
	if len(j.Events) != 32 || j.Version != 1 {
		t.Fatal("bound")
	}
	for _, e := range j.Events {
		if e.Instance != strings.Repeat("a", 32) || !scanHex.MatchString(e.Scan) {
			t.Fatal("identity")
		}
	}
	emitScan(scanAtCheckStart(), "checked", "error")
	j = readScan(t)
	if j.Events[31].Code != "error" {
		t.Fatal("error mapping")
	}
	f, _ := os.Stat(".xhs-scan-events/events.json")
	d, _ := os.Stat(".xhs-scan-events")
	if runtime.GOOS != "windows" && (f.Mode().Perm() != 0600 || d.Mode().Perm() != 0700) {
		t.Fatal("permissions")
	}
	b, _ := os.ReadFile(".xhs-scan-events/events.json")
	if len(b) > 32768 {
		t.Fatal("size")
	}
}

func TestScanAnchorSurvivesPolling(t *testing.T) {
	resetScan(t)
	id := randomScanID()
	emitScan(id, "waiting", "wait_started")
	for i := 0; i < 40; i++ {
		emitScan(scanAtCheckStart(), "checked", "not_logged_in")
	}
	emitScan(id, "saved", "save_succeeded")
	j := readScan(t)
	if len(j.Events) != 32 || j.Events[0].Scan != id || j.Events[0].Stage != "waiting" || j.Events[31].Stage != "saved" {
		t.Fatal("current scan anchor lost", j)
	}
	next := randomScanID()
	emitScan(next, "waiting", "wait_started")
	for i := 0; i < 40; i++ {
		emitScan(scanAtCheckStart(), "checked", "logged_in")
	}
	j = readScan(t)
	if j.Events[0].Scan != next || j.Events[0].Stage != "waiting" {
		t.Fatal("old anchor retained")
	}
}
func TestScanInvalidInstanceAndSymlink(t *testing.T) {
	resetScan(t)
	t.Setenv("XHS_SCAN_INSTANCE_ID", "private owner URL")
	emitScan(randomScanID(), "waiting", "wait_started")
	if _, e := os.Stat(".xhs-scan-events"); !os.IsNotExist(e) {
		t.Fatal("invalid instance accepted")
	}
	t.Setenv("XHS_SCAN_INSTANCE_ID", strings.Repeat("b", 32))
	if runtime.GOOS == "windows" {
		return
	}
	target := t.TempDir()
	if os.Symlink(target, ".xhs-scan-events") != nil {
		t.Fatal("symlink setup")
	}
	emitScan(randomScanID(), "waiting", "wait_started")
	items, _ := os.ReadDir(target)
	if len(items) != 0 {
		t.Fatal("symlink followed")
	}
}

func TestScanFailureSurvivesLaterPolls(t *testing.T) {
	resetScan(t)
	id := randomScanID()
	emitScan(id, "waiting", "wait_started")
	emitScan(id, "save_failed", "save_failed")
	for i := 0; i < 64; i++ {
		emitScan(scanAtCheckStart(), "checked", "not_logged_in")
	}
	events := readScan(t).Events
	if len(events) != 32 || events[0].Scan != id || events[0].Stage != "waiting" || events[1].Scan != id || events[1].Stage != "save_failed" {
		t.Fatal(events)
	}
}

func TestScanCheckKeepsItsStartingScan(t *testing.T) {
	resetScan(t)
	beforeQR := scanAtCheckStart()
	first, second := randomScanID(), randomScanID()
	emitScan(first, "waiting", "wait_started")
	started := scanAtCheckStart()
	emitScan(second, "waiting", "wait_started")
	emitScan(started, "checked", "not_logged_in")
	emitScan(beforeQR, "checked", "error")
	events := readScan(t).Events
	if events[2].Scan != first || events[3].Scan != strings.Repeat("0", 32) || scanAtCheckStart() != second {
		t.Fatal(events)
	}
}
