import test from 'node:test';
import assert from 'node:assert/strict';
import {
  afterBodyCompletion,
  loadAccountPicks,
  picksForAccount,
  picksStorageKey,
  saveAccountPicks,
  type Picked,
} from '../src/modules/information-library/selection.ts';

const secret: Picked = {
  id: '11111111-1111-4111-8111-111111111111',
  title: '甲同学未公开的收藏',
  snapshot_sha256: 'a'.repeat(64),
};
const own: Picked = {
  id: '22222222-2222-4222-8222-222222222222',
  title: '乙同学的资料',
  snapshot_sha256: 'b'.repeat(64),
};

function memory(initial: Record<string, string> = {}) {
  const items = new Map(Object.entries(initial));
  return {
    items,
    getItem(key: string) {
      return items.has(key) ? items.get(key)! : null;
    },
    setItem(key: string, value: string) {
      items.set(key, value);
    },
    removeItem(key: string) {
      items.delete(key);
    },
  };
}

test('completing a body preserves the other fixed inputs for the next analysis', () => {
  const selected = [
    { id: 'a', title: '微信', snapshot_sha256: 'original' },
    { id: 'b', title: '知乎', snapshot_sha256: 'empty' },
  ];
  const result = afterBodyCompletion(selected, {
    id: 'b',
    snapshot_sha256: 'filled',
  });
  assert.deepEqual(result, [
    selected[0],
    { ...selected[1], snapshot_sha256: 'filled' },
  ]);
  assert.equal(selected[1].snapshot_sha256, 'empty');
  assert.deepEqual(
    afterBodyCompletion(selected, { id: 'other', snapshot_sha256: 'new' }),
    selected,
  );
});

test('switching accounts does not reveal or resubmit the previous selection', () => {
  const accountKey = (userId: string) => `baoyan.information-picks.${userId}`;
  assert.equal(picksStorageKey('account-b'), accountKey('account-b'));
  assert.equal(picksStorageKey(null), null);
  assert.equal(picksStorageKey(''), null);
  const storage = memory({
    'baoyan.information-picks': JSON.stringify([secret]),
    [accountKey('account-a')]: JSON.stringify([secret]),
    [accountKey('account-b')]: JSON.stringify([own]),
  });

  const seen = loadAccountPicks(storage, 'account-b');
  assert.deepEqual(seen, [own]);
  assert.equal(storage.getItem('baoyan.information-picks'), null);
  assert.equal(storage.getItem(accountKey('account-a')), JSON.stringify([secret]));

  const carried = picksForAccount('account-a', 'account-b', [secret], storage);
  assert.deepEqual(carried.map((row) => row.id), [own.id]);
  assert.equal(JSON.stringify(carried).includes(secret.title), false);
  assert.equal(JSON.stringify(carried).includes(secret.id), false);
  saveAccountPicks(storage, 'account-b', carried);
  assert.equal(storage.getItem('baoyan.information-picks'), null);
  assert.equal(storage.getItem(accountKey('account-b')), JSON.stringify([own]));
  assert.equal(storage.getItem(accountKey('account-a')), JSON.stringify([secret]));

  const draft = {
    id: '33333333-3333-4333-8333-333333333333',
    title: '乙同学还没写回的勾选',
    snapshot_sha256: 'c'.repeat(64),
  };
  assert.deepEqual(
    picksForAccount('account-b', 'account-b', [own, draft], storage),
    [own, draft],
  );
  assert.deepEqual(picksForAccount(null, 'account-b', [secret], storage), [own]);
  assert.deepEqual(picksForAccount('account-b', null, [own], storage), []);
  assert.deepEqual(loadAccountPicks(storage, null), []);
});

test('a signed-out session does not read or write selection drafts', () => {
  let reads = 0;
  let writes = 0;
  const storage = {
    getItem() {
      reads += 1;
      return JSON.stringify([secret]);
    },
    setItem() {
      writes += 1;
    },
    removeItem() {
      writes += 1;
    },
  };
  assert.deepEqual(loadAccountPicks(storage, null), []);
  assert.deepEqual(loadAccountPicks(storage, undefined), []);
  assert.deepEqual(loadAccountPicks(storage, ''), []);
  saveAccountPicks(storage, null, [secret]);
  saveAccountPicks(storage, '', []);
  assert.deepEqual(picksForAccount('account-a', null, [secret], storage), []);
  assert.equal(reads, 0);
  assert.equal(writes, 0);
});
