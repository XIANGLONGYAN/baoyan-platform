package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"sync"
	"time"
)

type scanEvent struct {
	Instance  string `json:"instance_id"`
	Scan      string `json:"scan_id"`
	Stage     string `json:"stage"`
	Timestamp string `json:"timestamp"`
	Code      string `json:"code"`
}
type scanJournal struct {
	Version int         `json:"version"`
	Events  []scanEvent `json:"events"`
}

var scanEvents = struct {
	sync.Mutex
	instance string
	current  string
	events   []scanEvent
}{}
var scanStart sync.Mutex

var scanHex = regexp.MustCompile(`^[0-9a-f]{32}$`)

func randomScanID() string {
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		return ""
	}
	return hex.EncodeToString(b[:])
}
func scanInstance() string {
	if scanEvents.instance != "" {
		return scanEvents.instance
	}
	id := os.Getenv("XHS_SCAN_INSTANCE_ID")
	if id == "" {
		id = randomScanID()
	}
	if !scanHex.MatchString(id) {
		return ""
	}
	scanEvents.instance = id
	return id
}
func emitScan(scan, stage, code string) {
	scanEvents.Lock()
	defer scanEvents.Unlock()
	instance := scanInstance()
	if instance == "" {
		return
	}
	allowed := map[string]string{"waiting": "wait_started", "detected": "login_observed", "saving": "save_started", "saved": "save_succeeded", "save_failed": "save_failed", "detection_failed": "detection_failed", "timed_out": "wait_timeout", "replaced": "replaced"}
	if stage == "checked" {
		if code != "logged_in" && code != "not_logged_in" && code != "unknown" && code != "error" {
			return
		}
		scan = scanEvents.current
		if scan == "" {
			scan = "00000000000000000000000000000000"
		}
	} else if expected, ok := allowed[stage]; !ok || expected != code {
		return
	}
	if !scanHex.MatchString(scan) {
		return
	}
	if stage == "waiting" {
		scanEvents.current = scan
	}
	event := scanEvent{instance, scan, stage, time.Now().UTC().Format(time.RFC3339Nano), code}
	scanEvents.events = append(scanEvents.events, event)
	if len(scanEvents.events) > 32 {
		anchor := -1
		for i, item := range scanEvents.events {
			if item.Stage == "waiting" {
				anchor = i
			}
		}
		drop := 0
		if anchor == 0 {
			drop = 1
		}
		scanEvents.events = append(scanEvents.events[:drop], scanEvents.events[drop+1:]...)
	}
	data, err := json.Marshal(scanJournal{1, scanEvents.events})
	if err != nil || len(data) > 32768 {
		return
	}
	dir := ".xhs-scan-events"
	if err := os.Mkdir(dir, 0700); err != nil && !os.IsExist(err) {
		return
	}
	info, err := os.Lstat(dir)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return
	}
	if os.Chmod(dir, 0700) != nil {
		return
	}
	target := filepath.Join(dir, "events.json")
	if info, err := os.Lstat(target); err == nil && (!info.Mode().IsRegular() || info.Mode()&os.ModeSymlink != 0) {
		return
	}
	f, err := os.CreateTemp(dir, ".events-")
	if err != nil {
		return
	}
	name := f.Name()
	defer os.Remove(name)
	if f.Chmod(0600) != nil {
		f.Close()
		return
	}
	if _, err = f.Write(data); err != nil {
		f.Close()
		return
	}
	if f.Close() != nil {
		return
	}
	_ = os.Rename(name, target)
}
