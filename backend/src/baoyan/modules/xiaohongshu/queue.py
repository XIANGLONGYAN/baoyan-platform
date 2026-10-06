"""Huey owns queue mechanics; our repository owns user-visible task results."""

from huey import SqliteHuey

from .settings import Settings


def build_queue(settings: Settings):
    huey = SqliteHuey("baoyan-xhs-v01", filename=str(settings.queue_database),
                     results=False, immediate=False, timeout=10)

    def execute(task_id: str):
        from .store import TaskStore
        from .worker import execute_task
        execute_task(task_id, TaskStore(settings.database))

    # Huey serializes module + task name. These are durable wire identifiers,
    # retained so queued v0.1 messages survive this source-directory migration.
    execute.__module__ = "baoyan.xhs_research.queue"
    queued_execute = huey.task(name="baoyan.xhs_research.execute", retries=0)(execute)

    # Initialize storage now, avoiding a later file created with public permissions.
    huey.pending_count()
    settings.queue_database.chmod(0o600)
    return huey, queued_execute
