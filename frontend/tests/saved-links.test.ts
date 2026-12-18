import { test } from 'node:test';
import assert from 'node:assert/strict';
import { blockedSavedLinks, ownedNotes, visibleSavedLinks } from '../src/modules/mentor-outreach/savedLinks.ts';

const target = { name: '李老师', school: '复旦', department: '新闻' };
const other = { name: '改名后', school: '复旦', department: '新闻' };
const paperA = { id: 'n1', kind: 'paper', text: 'A 的论文', source: 'https://example.org/a', period: '2024' };
const projectB = { id: 'n2', kind: 'project', text: 'B 的项目', source: 'https://example.org/b', period: '2025' };
const legacy = { kind: 'paper', text: '旧笔记', source: 'https://example.org/c', period: '2023' };

function intent(revision: number, who: typeof target, notes: object[]) {
  return { id: 'i1', revision, origin: 'manual', homepage: '', match_question: '', created_at: '', updated_at: '',
    target, preferences: { archived: false, personal_info: { ...who, research_notes: notes } } } as any;
}

const versions = [intent(1, target, [paperA, legacy]), intent(2, other, [projectB]), intent(3, target, [paperA, projectB, legacy])];
const current = versions[2];

test('a note stays with the identity it was first recorded under after a rename round trip', () => {
  const owners = ownedNotes(versions);
  assert.equal(owners.size, 3);
  assert.deepEqual([...blockedSavedLinks(current, versions)], ['https://example.org/b']);
  assert.deepEqual(visibleSavedLinks(current, versions, 'ready').map(n => n.source), ['https://example.org/a', 'https://example.org/c']);
});

test('saved links stay hidden until version history confirms ownership', () => {
  assert.deepEqual(visibleSavedLinks(current, versions, 'pending'), []);
  assert.deepEqual(visibleSavedLinks(current, versions, 'error'), []);
  assert.deepEqual(visibleSavedLinks(current, undefined, 'ready'), []);
  assert.deepEqual(visibleSavedLinks(intent(3, other, [projectB]), versions, 'ready').map(n => n.source), ['https://example.org/b']);
});

test('training notes are never offered as saved links', () => {
  const withTraining = intent(1, target, [paperA, { ...projectB, kind: 'training' }]);
  assert.deepEqual(visibleSavedLinks(withTraining, [withTraining], 'ready').map(n => n.source), ['https://example.org/a']);
  assert.deepEqual([...blockedSavedLinks(withTraining, [withTraining])], []);
});

test('a source shared by both identities stays available for the current one', () => {
  const shared = 'https://example.org/shared';
  const mine = { id: 'n3', kind: 'project', text: '甲的项目', source: shared, period: '2024' };
  const theirs = { id: 'n4', kind: 'project', text: '乙的项目', source: shared, period: '2024' };
  const history = [intent(1, target, [mine]), intent(2, other, [theirs]), intent(3, target, [mine, theirs])];
  const now = history[2];
  assert.deepEqual([...blockedSavedLinks(now, history)], []);
  assert.deepEqual(visibleSavedLinks(now, history, 'ready').map(n => n.source), [shared]);
});
