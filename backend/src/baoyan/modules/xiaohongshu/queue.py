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

    def discovery(task_id: str):
        from ..mentor_matching.discovery import DiscoveryStore
        from ..mentor_matching.discovery_engine import execute_discovery
        execute_discovery(task_id, DiscoveryStore(settings.data_dir / 'mentor-discovery.sqlite3'))

    discovery.__module__ = "baoyan.modules.mentor_matching.discovery"
    huey.discovery_enqueue = huey.task(name="baoyan.mentor_discovery.execute", retries=0)(discovery)

    # Initialize storage now, avoiding a later file created with public permissions.
    huey.pending_count()
    settings.queue_database.chmod(0o600)
    return huey, queued_execute
