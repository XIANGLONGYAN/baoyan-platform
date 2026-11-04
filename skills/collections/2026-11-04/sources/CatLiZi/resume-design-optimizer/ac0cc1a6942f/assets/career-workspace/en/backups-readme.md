# Original Resume Backups

Before the first local edit in Route B, create a workflow-immutable byte-for-byte backup. “Workflow-immutable” means later steps never edit or replace it; it does not claim a filesystem immutable flag unless that flag was actually set and verified.

Record each backup in `backup-index.csv` with its authorized source reference, backup path, SHA-256, byte size, time, and method. Refuse a destination collision and create a new backup ID instead of overwriting. Do not change Git tracking or upload the backup.
