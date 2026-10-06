"""Huey owns queue mechanics; our repository owns user-visible task results."""

from huey import SqliteHuey

from .settings import Settings


def build_queue(settings: Settings):
    huey = SqliteHuey("baoyan-xhs-v01", filename=str(settings.queue_database),
                     results=False, immediate=False, timeout=10)

    @huey.task(name="baoyan.xhs_research.execute", retries=0)
    def execute(task_id: str):
        from .store import TaskStore
        from .worker import execute_task
        execute_task(task_id, TaskStore(settings.database))

    # Initialize storage now, avoiding a later file created with public permissions.
    huey.pending_count()
    settings.queue_database.chmod(0o600)
    return huey, execute
