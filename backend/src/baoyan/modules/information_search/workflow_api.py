from uuid import UUID
from fastapi import BackgroundTasks, Depends, Query
from .workflow_models import TurnRequest, SteerRequest, ConfirmRequest, TurnView, WorkflowRecovery, WechatRetry
from .workflow_runtime import Workflow
from .workflow_models import ReadingSelection, ReadingSupplement


def install(router,path,owner_dependency,execute,*,runner=None,verify=None,tasks=None,cached_plan=None,preference_reader=None,feedback_reader=None,library=None):
    runtime=Workflow(path,execute,runner=runner,verify=verify,tasks=tasks,cached_plan=cached_plan,preference_reader=preference_reader,feedback_reader=feedback_reader,library=library)

    @router.post('/workflow/turns',response_model=TurnView)
    async def turn(payload:TurnRequest,owner:str=Depends(owner_dependency)):
        return await runtime.start(owner,payload)

    @router.post('/workflow/tasks/{task}/turns/{turn}/steer',response_model=TurnView)
    async def steer(task:UUID, turn:UUID, payload:SteerRequest, background:BackgroundTasks, owner:str=Depends(owner_dependency)):
        row, created = runtime.store.steer(owner, task, turn, payload)
        if created:
            background.add_task(runtime._process, owner, row)
        return runtime.view(row)

    @router.get('/workflow/tasks/{task}/turns/{turn}',response_model=TurnView)
    def read(task:UUID,turn:UUID,offset:int=Query(0,ge=0),owner:str=Depends(owner_dependency)):
        row=runtime.store.turn(owner,task,turn)
        view=runtime.view(row,offset)
        if row['state']=='completed':
            import json
            data=json.loads(row['data'])
            displayed = [card.doc_id for card in view.cards]
            exposed = list(dict.fromkeys(data.get('exposed_doc_ids', []) + displayed))
            if displayed == data.get('displayed_doc_ids', []) and exposed == data.get('exposed_doc_ids', []):
                return view
            data.update(displayed_doc_ids=displayed, exposed_doc_ids=exposed)
            # A retry or concurrent page read may have committed a newer snapshot.
            with runtime.store.db() as db:
                changed = db.execute(
                    "UPDATE search_turns SET data=? WHERE owner=? AND task=? AND id=? AND state='completed' AND claim=? AND data=?",
                    (json.dumps(data, ensure_ascii=False), owner, str(task), str(turn), row['claim'], row['data']),
                ).rowcount
            if not changed:
                return runtime.view(runtime.store.turn(owner, task, turn), offset)
        return view

    @router.post('/workflow/tasks/{task}/turns/{turn}/confirm',response_model=TurnView)
    async def confirm(task:UUID,turn:UUID,payload:ConfirmRequest,owner:str=Depends(owner_dependency)):
        return await runtime.confirm(owner,task,turn,payload)

    @router.delete('/workflow/tasks/{task}/turns/{turn}',status_code=204)
    def cancel(task:UUID,turn:UUID,owner:str=Depends(owner_dependency)):
        runtime.store.cancel(owner,task,turn)
    @router.post('/workflow/tasks/{task}/turns/{turn}/recover',response_model=TurnView)
    async def recover(task:UUID,turn:UUID,payload:WorkflowRecovery,owner:str=Depends(owner_dependency)):
        return await runtime.recover(owner,task,turn,payload.task_id)

    @router.post('/workflow/tasks/{task}/turns/{turn}/wechat/retry',response_model=TurnView)
    async def retry_wechat(task:UUID,turn:UUID,payload:WechatRetry,owner:str=Depends(owner_dependency)):
        return await runtime.retry_wechat(owner,task,turn,payload.token)

    @router.post('/workflow/tasks/{task}/turns/{turn}/reading', response_model=ReadingSupplement)
    async def reading(task:UUID, turn:UUID, payload:ReadingSelection, owner:str=Depends(owner_dependency)):
        from .workflow_reading import supplement
        return await supplement(runtime, owner, task, turn, payload)

    from ..xiaohongshu.library.schemas import Item
    @router.post('/workflow/tasks/{task}/turns/{turn}/cards/{identifier}',response_model=Item)
    def save_card(task:UUID,turn:UUID,identifier:str,owner:str=Depends(owner_dependency)):
        return runtime.save_card(owner,task,turn,identifier)
    from . import diandian_turn
    diandian_turn.install(router,runtime.store,owner_dependency,runtime.retry_diandian)
    return runtime
