-- Synthetic owners. Exported after confirmation and cancellation with PR #84 at f58497ce.
BEGIN TRANSACTION;
CREATE TABLE follow_evidence (
                follow_id TEXT NOT NULL REFERENCES follows(id) ON DELETE CASCADE,
                source_key TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL,
                excerpt TEXT NOT NULL, found INTEGER NOT NULL,
                PRIMARY KEY(follow_id, source_key));
CREATE TABLE follows (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, platform TEXT NOT NULL,
                target TEXT NOT NULL, label TEXT NOT NULL, criteria TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 0, due INTEGER,
                lease_token TEXT, lease_until INTEGER, last_checked INTEGER, error TEXT,
                UNIQUE(owner, platform, target));
INSERT INTO "follows" VALUES('116082d554ed4b90b5750bf003a61dc4','kept','wechat','biz:fixture01','fixture','{"publisher_id": "fixture01", "name": "fixture", "selected_only": true}',0,NULL,NULL,NULL,NULL,NULL);
CREATE TABLE wechat_invitations(owner TEXT, id TEXT, account TEXT, label TEXT, PRIMARY KEY(owner,id));
INSERT INTO "wechat_invitations" VALUES('kept','844371f0f4d82cf14116c2822bc9b4763bcdf70f40971870a68a0ec865079099','biz:fixture01','fixture');
INSERT INTO "wechat_invitations" VALUES('removed','844371f0f4d82cf14116c2822bc9b4763bcdf70f40971870a68a0ec865079099','biz:fixture01','fixture');
COMMIT;
