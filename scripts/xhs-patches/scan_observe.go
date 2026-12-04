package main

import "context"

func (s *XiaohongshuService) observeScan(ctx context.Context, seq uint64, scan string, wait func(context.Context) string, save func() error) {
	outcome := wait(ctx)
	s.logins.mu.Lock()
	defer s.logins.mu.Unlock()
	if s.logins.seq != seq {
		emitScan(scan, "replaced", "replaced")
		return
	}
	if outcome != "detected" {
		if outcome == "timed_out" {
			emitScan(scan, "timed_out", "wait_timeout")
		} else {
			emitScan(scan, "detection_failed", "detection_failed")
		}
		return
	}
	emitScan(scan, "detected", "login_observed")
	emitScan(scan, "saving", "save_started")
	if err := save(); err != nil {
		emitScan(scan, "save_failed", "save_failed")
		return
	}
	emitScan(scan, "saved", "save_succeeded")
}
