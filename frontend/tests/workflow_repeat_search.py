"""Browser regression for known failed turns and uncertain POST delivery."""
from playwright.sync_api import expect

def check_retries(page,base_url):
    posted=[]; records={}; responses=[]
    def handle(route):
        req=route.request
        if req.method=='POST' and req.url.endswith('/workflow/turns'):
            body=req.post_data_json; posted.append(body)
            outcome=responses.pop(0)
            key=body['task_id']+':'+body['turn_id']
            if outcome=='lost-before-insert':
                return route.abort()
            state='failed' if outcome=='failed' else 'completed'
            view=dict(task_id=body['task_id'],turn_id=body['turn_id'],scope_version=body['expected_scope_version']+1,state=state,
                      questions=[],cards=[],answer_blocks=[],platform_status={},has_more=False,can_continue=True,recovery_tasks=[])
            records[key]=view
            if outcome=='lost-completed':
                return route.abort()
            return route.fulfill(json=view)
        if req.method=='GET' and '/turns/' in req.url:
            path=req.url.split('?')[0].split('/')
            key=path[-3]+':'+path[-1]
            if key in records:return route.fulfill(json=records[key])
            return route.fulfill(status=404,json={'detail':{'code':'SEARCH_TURN_NOT_FOUND'}})
        route.continue_()
    page.route('**/information-search/workflow/**',handle)
    page.goto(base_url)
    search=page.get_by_role('button',name='开始搜索',exact=True);page.locator('#workflow-question').fill('中南大学材料学院导师推荐')
    def click(button,outcome):
        responses.append(outcome)
        with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/workflow/turns')):button.click()
        if outcome in ('failed','lost-before-insert','lost-completed'):
            expect(page.get_by_role('alert').last).to_be_visible()
        else:expect(page.get_by_role('button',name='继续寻找',exact=True)).to_be_visible()
        return posted[-1]
    first=click(search,'failed'); second=click(search,'completed')
    assert first['turn_id']!=second['turn_id'] and second['expected_scope_version']==0
    page.get_by_role('button',name='我想追问').click()
    page.get_by_label('追问内容').fill('想看计算方向')
    follow=page.get_by_role('button',name='发送追问',exact=True)
    third=click(follow,'failed');fourth=click(follow,'completed')
    assert third['task_id']==fourth['task_id']==second['task_id'] and third['turn_id']!=fourth['turn_id']
    assert third['expected_scope_version']==1 and fourth['expected_scope_version']==2
    assert fourth['displayed_turn_id']==second['turn_id']
    quick=page.get_by_role('button',name='再找一些',exact=True)
    fifth=click(quick,'lost-before-insert');sixth=click(quick,'completed')
    assert fifth==sixth
    seventh=click(page.get_by_role('button',name='继续寻找',exact=True),'lost-completed')
    quick.click()
    expect(page.get_by_role('alert')).to_have_count(0)
    assert len(posted)==7 and seventh['turn_id']!=sixth['turn_id']
    print('PASS: fresh new-search and follow-up retries, preserved scope/display, identical shortcut retry after lost request, retrieved completed turn after lost response without duplicate POST.')
