"""Huey owns queue mechanics; our repository owns user-visible task results."""

from huey import SqliteHuey, crontab

from .modules.xiaohongshu.settings import Settings


def build_queue(settings: Settings):
    huey = SqliteHuey("baoyan-xhs-v01", filename=str(settings.queue_database),
                     results=False, immediate=False, timeout=10)

    def execute(task_id: str):
        from .modules.xiaohongshu.store import TaskStore
        from .modules.xiaohongshu.worker import execute_task
        execute_task(task_id, TaskStore(settings.database))

    def prune_evidence_tasks():
        from .modules.xiaohongshu.store import TaskStore
        TaskStore(settings.database).prune_evidence()

    huey.periodic_task(crontab(minute='4-59/5'), name="baoyan.xhs_research.prune_evidence", retries=0)(prune_evidence_tasks)

    # Huey serializes module + task name. These are durable wire identifiers,
    # retained so queued v0.1 messages survive this source-directory migration.
    execute.__module__ = "baoyan.xhs_research.queue"
    queued_execute = huey.task(name="baoyan.xhs_research.execute", retries=0)(execute)

    def discovery(task_id: str):
        from .modules.mentor_matching.discovery import DiscoveryStore
        from .modules.mentor_matching.discovery_engine import execute_discovery
        execute_discovery(task_id, DiscoveryStore(settings.data_dir / 'mentor-discovery.sqlite3'))

    discovery.__module__ = "baoyan.modules.mentor_matching.discovery"
    huey.discovery_enqueue = huey.task(name="baoyan.mentor_discovery.execute", retries=0)(discovery)

    def interview(command_id: str):
        from .modules.interview.store import InterviewStore
        from .modules.interview.service import execute
        execute(command_id, InterviewStore(settings.data_dir / 'interview.sqlite3'))

    interview.__module__ = "baoyan.modules.interview.service"
    huey.interview_enqueue = huey.task(name="baoyan.interview.execute", retries=0)(interview)

    def notices(job_id: str):
        from .modules.official_notices.store import NoticeStore
        from .modules.official_notices.service import execute
        notice_store = NoticeStore(settings.data_dir / 'official-notices.sqlite3')
        execute(job_id, notice_store)
        from .modules.official_notices.following import finish, enqueue_check
        next_job = finish(notice_store, notice_store.get(job_id))
        if next_job:
            enqueue_check(notice_store, next_job, huey.notice_enqueue)

    notices.__module__ = "baoyan.modules.official_notices.service"
    huey.notice_enqueue = huey.task(name="baoyan.notices.execute", retries=0)(notices)

    def dispatch_notices():
        from .modules.official_notices.store import NoticeStore
        from .modules.official_notices.service import dispatch_due
        store = NoticeStore(settings.data_dir / 'official-notices.sqlite3')
        dispatch_due(store, huey.notice_enqueue)

    dispatch_notices.__module__ = "baoyan.modules.official_notices.service"
    huey.notice_dispatch = huey.periodic_task(crontab(minute='*/5'), name="baoyan.notices.dispatch", retries=0)(dispatch_notices)

    def dispatch_colleges():
        from .modules.official_notices.store import NoticeStore
        from .modules.official_notices.following import dispatch_due
        store = NoticeStore(settings.data_dir / 'official-notices.sqlite3')
        dispatch_due(store, huey.notice_enqueue, batch_limit=5)

    dispatch_colleges.__module__ = "baoyan.modules.official_notices.following"
    huey.college_dispatch = huey.periodic_task(
        crontab(), name="baoyan.notices.colleges", retries=0)(dispatch_colleges)

    wechat_dispatch = None

    @huey.on_shutdown()
    def stop_wechat_dispatch():
        nonlocal wechat_dispatch
        if wechat_dispatch is not None:
            wechat_dispatch.close()
            wechat_dispatch = None

    def dispatch_information_follows(verification=None):
        nonlocal wechat_dispatch
        from .modules.information_search.follow_dispatch import WechatDispatch
        from .modules.information_search.follow_runner import run_due
        from .modules.information_search.follows import Store
        from .modules.xiaohongshu.store import TaskStore
        from .modules.zhihu.connector import ZhihuSearch

        if wechat_dispatch is None:
            wechat_dispatch = WechatDispatch()
        store = Store(settings.data_dir / 'information-follows.sqlite3')
        checks = wechat_dispatch.dispatch(store, verification)
        if verification:
            return checks

        # Browser-backed searches retain the existing single-worker execution.
        try:
            zhihu = ZhihuSearch.from_environment(quota_lock=settings.data_dir / 'zhihu-quota.sqlite3')
        except ValueError:
            zhihu = None
        run_due(store,
                task_store=TaskStore(settings.database), xhs_enabled=settings.collection_enabled,
                zhihu_searcher=zhihu, wechat_only=False)
        return checks

    dispatch_information_follows.__module__ = "baoyan.modules.information_search.follow_runner"
    huey.information_follow_dispatch = huey.periodic_task(
        crontab(), name="baoyan.information_search.follows", retries=0,
    )(dispatch_information_follows)

    @huey.task(name="baoyan.information_search.wechat_verification", retries=0)
    def verification_enqueue(owner: str, identifier: str, token: str):
        return dispatch_information_follows((owner, identifier, token))

    huey.verification_enqueue = verification_enqueue

    keyword_dispatch = None

    @huey.on_shutdown()
    def stop_keyword_dispatch():
        nonlocal keyword_dispatch
        if keyword_dispatch is not None:
            keyword_dispatch.close()
            keyword_dispatch = None

    @huey.periodic_task(crontab(), name="baoyan.message_sources.scheduled_keywords", retries=0)
    def dispatch_keyword_watches():
        nonlocal keyword_dispatch
        from .modules.message_sources.scheduled_sources import KeywordDispatch
        if keyword_dispatch is None:
            keyword_dispatch = KeywordDispatch(enqueue=queued_execute)
        return keyword_dispatch.submit(settings)

    def reading(job_id: str):
        from .modules.reading.store import ReadingStore
        from .modules.reading.service import execute
        from .modules.materials.store import MaterialStore
        execute(job_id, ReadingStore(settings.data_dir / 'reading'), MaterialStore(settings.data_dir / 'materials'))

    reading.__module__ = "baoyan.modules.reading.service"
    huey.reading_enqueue = huey.task(name="baoyan.reading.execute", retries=0)(reading)

    def outreach(job_id: str):
        from .modules.mentor_matching.outreach.store import OutreachStore
        from .modules.mentor_matching.outreach.service import execute
        execute(job_id, OutreachStore(settings.data_dir / 'mentor-outreach.sqlite3'))

    outreach.__module__ = "baoyan.modules.mentor_matching.outreach.service"
    huey.outreach_enqueue = huey.task(name="baoyan.mentor_outreach.execute", retries=0)(outreach)

    def collaboration(job_id: str):
        from .modules.mentor_matching.intents.store import IntentStore
        from .modules.mentor_matching.intents.collaboration_store import NetworkStore
        from .modules.mentor_matching.intents.collaboration import execute
        intents = IntentStore(settings.data_dir / 'mentor-intents.sqlite3')
        intents.init()
        execute(job_id, NetworkStore(intents))

    collaboration.__module__ = "baoyan.modules.mentor_matching.intents.collaboration"
    huey.collaboration_enqueue = huey.task(name="baoyan.mentor_collaboration.execute", retries=0)(collaboration)

    def revision(job_id: str):
        from .modules.materials.revision.store import RevisionStore
        from .modules.materials.revision.service import execute
        execute(job_id, RevisionStore(settings.data_dir / 'material-revisions.sqlite3'))

    revision.__module__ = "baoyan.modules.materials.revision.service"
    huey.revision_enqueue = huey.task(name="baoyan.material_revision.execute", retries=0)(revision)

    def mentor_library(task_id: str):
        from .modules.mentor_matching.library.recommendations import Recommendations
        from .modules.mentor_matching.library.explanation import execute
        execute(task_id, Recommendations(settings.data_dir / 'mentor-recommendations.sqlite3'))

    mentor_library.__module__ = "baoyan.modules.mentor_matching.library.explanation"
    huey.mentor_library_enqueue = huey.task(name="baoyan.mentor_library.execute", retries=0)(mentor_library)

    # Initialize storage now, avoiding a later file created with public permissions.
    huey.pending_count()
    settings.queue_database.chmod(0o600)
    return huey, queued_execute
