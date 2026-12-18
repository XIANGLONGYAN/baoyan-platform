import { test } from 'node:test';
import assert from 'node:assert/strict';
import { blockedSavedLinks, identityChanged, normalizeSavedLink, ownedNotes, visibleSavedLinks } from '../src/modules/mentor-outreach/savedLinks.ts';

const target = { name: '李老师', school: '复旦', department: '新闻' };
const other = { name: '改名后', school: '复旦', department: '新闻' };
const paperA = { id: 'n1', kind: 'paper', text: 'A 的论文', source: 'https://synthetic.edu.cn/a', period: '2024' };
const projectB = { id: 'n2', kind: 'project', text: 'B 的项目', source: 'https://synthetic.edu.cn/b', period: '2025' };
const legacy = { kind: 'paper', text: '旧笔记', source: 'https://synthetic.edu.cn/c', period: '2023' };

function intent(revision: number, who: typeof target, notes: object[]) {
  return { id: 'i1', revision, origin: 'manual', homepage: '', match_question: '', created_at: '', updated_at: '',
    target, preferences: { archived: false, personal_info: { ...who, research_notes: notes } } } as any;
}

const versions = [intent(1, target, [paperA, legacy]), intent(2, other, [projectB]), intent(3, target, [paperA, projectB, legacy])];
const current = versions[2];

test('a note stays with the identity it was first recorded under after a rename round trip', () => {
  const owners = ownedNotes(versions);
  assert.equal(owners.size, 3);
  assert.deepEqual([...blockedSavedLinks(current, versions)], ['https://synthetic.edu.cn/b']);
  assert.deepEqual(visibleSavedLinks(current, versions, 'ready').map(n => n.source), ['https://synthetic.edu.cn/a', 'https://synthetic.edu.cn/c']);
});

test('saved links stay hidden until version history confirms ownership', () => {
  assert.deepEqual(visibleSavedLinks(current, versions, 'pending'), []);
  assert.deepEqual(visibleSavedLinks(current, versions, 'error'), []);
  assert.deepEqual(visibleSavedLinks(current, undefined, 'ready'), []);
  assert.deepEqual(visibleSavedLinks(intent(3, other, [projectB]), versions, 'ready').map(n => n.source), ['https://synthetic.edu.cn/b']);
});

test('training notes are never offered as saved links', () => {
  const withTraining = intent(1, target, [paperA, { ...projectB, kind: 'training' }]);
  assert.deepEqual(visibleSavedLinks(withTraining, [withTraining], 'ready').map(n => n.source), ['https://synthetic.edu.cn/a']);
  assert.deepEqual([...blockedSavedLinks(withTraining, [withTraining])], []);
});

test('a source shared by both identities stays available for the current one', () => {
  const shared = 'https://synthetic.edu.cn/shared';
  const mine = { id: 'n3', kind: 'project', text: '甲的项目', source: shared, period: '2024' };
  const theirs = { id: 'n4', kind: 'project', text: '乙的项目', source: shared, period: '2024' };
  const history = [intent(1, target, [mine]), intent(2, other, [theirs]), intent(3, target, [mine, theirs])];
  const now = history[2];
  assert.deepEqual([...blockedSavedLinks(now, history)], []);
  assert.deepEqual(visibleSavedLinks(now, history, 'ready').map(n => n.source), [shared]);
});

test('history blocks links from deleted notes and compares URLs like the backend', () => {
  const third = { name: '丙老师', school: '复旦', department: '新闻' };
  const shared = 'https://Synthetic.EDU.cn:443/shared/';
  const mine = { id: 'n5', kind: 'project', text: '甲的项目', source: shared, period: '2024' };
  const theirs = { id: 'n6', kind: 'project', text: '乙的项目', source: 'https://synthetic.edu.cn/shared/#top', period: '2024' };
  // 甲 recorded the link, then deleted the note; 乙 still owns it.
  const history = [intent(1, target, [mine]), intent(2, target, []), intent(3, other, [theirs]), intent(4, third, [])];
  // Even though 甲's current version no longer has the note, history still proves 甲 owned it.
  assert.deepEqual([...blockedSavedLinks(history[1], history)], []);
  assert.deepEqual([...blockedSavedLinks(history[2], history)], []);
  // 丙 never owned the URL, and URLs differing only by case, default port and fragment compare equal.
  assert.deepEqual([...blockedSavedLinks(history[3], history)], ['https://synthetic.edu.cn/shared/']);
  const onlyMineDeleted = [intent(1, target, [{ ...mine, source: 'https://synthetic.edu.cn/mine' }]), intent(2, target, [])];
  assert.deepEqual([...blockedSavedLinks(onlyMineDeleted[1], onlyMineDeleted)], []);
  assert.equal(normalizeSavedLink('https://Synthetic.EDU.cn:443/shared/#top'), 'https://synthetic.edu.cn/shared/');
  assert.equal(normalizeSavedLink('https://user:pass@synthetic.edu.cn/a'), null);
  assert.equal(normalizeSavedLink('https://example.org/a'), null);
});

test('a changed identity also blocks links from the original search snapshot', () => {
  const snapshot = { id: 's1', title: '官网', url: 'https://synthetic.edu.cn/snapshot', text: '公开资料' };
  const renamed = { ...intent(2, other, []), sources: [snapshot] };
  const history = [intent(1, target, []), renamed];
  assert.equal(identityChanged(renamed), true);
  assert.deepEqual([...blockedSavedLinks(renamed, history)], ['https://synthetic.edu.cn/snapshot']);
});

test('percent-encoded and raw paths compare equal like the backend', () => {
  const raw = { id: 'n8', kind: 'paper', text: '中文路径', source: 'https://synthetic.edu.cn/中', period: '2024' };
  const encoded = { id: 'n9', kind: 'paper', text: '编码路径', source: 'https://synthetic.edu.cn/%E4%B8%AD', period: '2024' };
  const history = [intent(1, target, []), intent(2, other, [raw]), intent(3, target, [])];
  // 甲 never recorded /中, so 乙's raw path blocks the encoded spelling 甲 pasted.
  assert.deepEqual([...blockedSavedLinks(history[2], history)], ['https://synthetic.edu.cn/%E4%B8%AD']);
  const shared = [intent(1, target, [encoded]), intent(2, other, [raw]), intent(3, target, [encoded])];
  assert.deepEqual([...blockedSavedLinks(shared[2], shared)], []);
  assert.equal(normalizeSavedLink('https://synthetic.edu.cn/中'), 'https://synthetic.edu.cn/%E4%B8%AD');
  assert.equal(normalizeSavedLink('https://synthetic.edu.cn/%e4%b8%ad'), 'https://synthetic.edu.cn/%E4%B8%AD');
});

test('a source with trailing description text is not offered but still blocks other identities', () => {
  const freeText = { id: 'n11', kind: 'paper', text: '带说明', source: 'https://synthetic.edu.cn/paper/a 论文原文', period: '2024' };
  const mine = intent(1, target, [freeText, paperA]);
  assert.deepEqual(visibleSavedLinks(mine, [mine], 'ready').map(n => n.source), [paperA.source]);
  const history = [intent(1, target, []), intent(2, other, [freeText]), intent(3, target, [])];
  assert.deepEqual([...blockedSavedLinks(history[2], history)], ['https://synthetic.edu.cn/paper/a%20%E8%AE%BA%E6%96%87%E5%8E%9F%E6%96%87']);
});

test('links outside the allowed academic domains are never offered', () => {
  const outside = { id: 'n10', kind: 'paper', text: '外部链接', source: 'https://example.org/paper/a', period: '2024' };
  const mine = intent(1, target, [outside, paperA]);
  assert.deepEqual(visibleSavedLinks(mine, [mine], 'ready').map(n => n.source), ['https://synthetic.edu.cn/a']);
});

test('training notes do not block saved links', () => {
  const training = { id: 'n7', kind: 'training', text: '培训', source: 'https://synthetic.edu.cn/training', period: '2024' };
  const history = [intent(1, target, [training]), intent(2, other, []), intent(3, target, [training])];
  assert.deepEqual([...blockedSavedLinks(history[2], history)], []);
});
