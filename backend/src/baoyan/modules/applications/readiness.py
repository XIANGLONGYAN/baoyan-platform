"""Read-only checks of an explicitly selected application version.

The project and material references are never rebound to newer versions. Availability
is observed at checked_at; it is not evidence of eligibility or actual submission.
"""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from .schemas import ProjectRead


class ReadinessItem(BaseModel):
    item_id: UUID
    title: str
    done: bool
    material_id: UUID | None
    material_revision: int | None
    material_title: str | None
    availability: Literal['available', 'unlinked', 'unavailable', 'unversioned']
    notes: list[str]


class ReadinessTime(BaseModel):
    kind: Literal['application', 'interview', 'follow_up', 'offer']
    label: str
    at: str | None
    state: Literal['unknown', 'past', 'upcoming']
    note: str


class ReadinessReport(BaseModel):
    project: ProjectRead
    checked_at: str
    timezone: Literal['Asia/Shanghai'] = 'Asia/Shanghai'
    items: list[ReadinessItem]
    times: list[ReadinessTime]
    notes: list[str]
    markdown: str


def check(project, materials, owner, *, instant=None):
    instant = instant or datetime.now(timezone.utc)
    refs = {r.item_id: r for r in project.material_refs}
    items = []
    for item in project.data.checklist:
        snapshot = refs.get(item.id)
        notes = []
        title = snapshot.title if snapshot else None
        if not item.done:
            notes.append('本人尚未标记准备完成')
        if item.material_id is None:
            state = 'unlinked'
            notes.append('未关联材料；纸质或线下材料请本人另行核对')
        elif item.material_revision is None:
            state = 'unversioned'
            notes.append('这版记录没有固定材料版本，请回到项目核对后另存新版本')
        else:
            document = materials.read(owner, item.material_id, item.material_revision)
            state = 'available' if document else 'unavailable'
            if document:
                title = title or document.title
                if not document.body.strip():
                    notes.append('所选版本正文为空，请核对材料内容')
            else:
                notes.append('所选材料版本当前无法读取；保留原编号、版本及标题快照')
        items.append(ReadinessItem(item_id=item.id, title=item.title, done=item.done,
                                   material_id=item.material_id, material_revision=item.material_revision,
                                   material_title=title, availability=state, notes=notes))
    data = project.data
    times = []
    for kind, label, value in [('application', '申请截止', data.deadline), ('interview', '面试时间', data.interview_at),
                               ('follow_up', '联系跟进', data.follow_up_at), ('offer', 'Offer确认期限', data.offer.confirm_by if data.offer else None)]:
        state = 'unknown' if value is None else 'past' if value < instant else 'upcoming'
        times.append(ReadinessTime(kind=kind, label=label, at=value.isoformat() if value else None,
                                  state=state, note='未填写，按项目要求核对' if state == 'unknown' else
                                  '该时刻已过；历史申请可能正常，请对照原通知' if state == 'past' else '请对照原通知核对日期和时刻'))
    notes = ['检查仅覆盖这版已列出的材料与日期，不证明资格、材料内容正确或已向学校提交。',
             '材料可读性是本次检查时的状态；下载保留本次检查结果，不重新绑定最新版。']
    if not items:
        notes.append('这版项目没有材料项，请依据官方要求补充清单。')
    if not data.source_url:
        notes.append('这版项目没有来源链接，请核对官方要求。')
    result = ReadinessReport(project=project, checked_at=instant.isoformat(), items=items, times=times, notes=notes, markdown='')
    result.markdown = render(result)
    return result


def render(report):
    # Plain, escaped Markdown; imported titles cannot inject links or table rows.
    def cell(value):
        return str(value if value is not None else '未填写').replace('\\', '\\\\').replace('|', '\\|').replace('\n', ' ').replace('\r', ' ').replace('<', '&lt;').replace('>', '&gt;')
    project = report.project
    lines = [f'# 申请检查清单 · {cell(project.data.school)}', '', f'项目编号：{project.id}',
             f'项目固定版本：v{project.revision}', f'检查时间：{report.checked_at}', '日期展示时区：Asia/Shanghai', '',
             f'院系／项目：{cell(project.data.department)} / {cell(project.data.program)}',
             f'来源：{cell(project.data.source_url)}', '', '| 材料项 | 本人准备状态 | 固定材料编号 | 固定版本 | 材料标题快照 | 本次核对 |',
             '| --- | --- | --- | --- | --- | --- |']
    for item in report.items:
        lines.append('| ' + ' | '.join(cell(v) for v in [item.title, '已标记完成' if item.done else '未完成', item.material_id,
                     f'v{item.material_revision}' if item.material_revision else None, item.material_title, '；'.join(item.notes) or '固定版本可读取，内容仍需本人核对']) + ' |')
    lines.extend(['', '| 时间事项 | 原记录时刻（含时区） | 待核对事项 |', '| --- | --- | --- |'])
    for item in report.times:
        lines.append('| ' + ' | '.join(cell(v) for v in [item.label, item.at, item.note]) + ' |')
    lines.extend(['', *[f'- {cell(note)}' for note in report.notes], ''])
    return '\n'.join(lines)


def create_router(store, materials, owner_dependency):
    router = APIRouter(tags=['application-readiness'])

    @router.get('/projects/{identifier}/readiness', response_model=ReadinessReport)
    def report(identifier: UUID, revision: int | None = Query(default=None, ge=1), owner: str = Depends(owner_dependency)):
        project = store.read(owner, identifier, revision)
        if not project:
            raise HTTPException(404, detail={'code': 'APPLICATION_NOT_FOUND'})
        return check(project, materials, owner)

    return router
