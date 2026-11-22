import assert from 'node:assert/strict';
import test from 'node:test';
import { extractFields } from '../src/modules/applications/noticeFields.ts';

test('reads Beijing times and preserves both candidate interview dates for review', () => {
  const fields = extractFields('示例大学信息学院预推免通知\n报名截止时间：\n2027年6月5日 17:00\n面试：2027-06-08 下午2点半；面试：2027年6月9日中午11:30');
  assert.equal(fields.find(r=>r.field==='deadline')?.value,'2027-06-05T17:00');
  assert.deepEqual(fields.filter(r=>r.field==='interview_at').map(r=>r.value),['2027-06-08T14:30','2027-06-09T11:30']);
});
test('keeps missing clocks unresolved, skips invalid dates and ambiguous ranges', () => {
  for (const s of ['面试：2027年2月29日','面试：6月8日上午9点','报名截止：2027年6月1日至6月5日','面试时间另行通知']) {
    assert.deepEqual(extractFields(s),[]);
  }
  assert.equal(extractFields('面试：2027年6月8日')[0].value,'2027-06-08');
});
