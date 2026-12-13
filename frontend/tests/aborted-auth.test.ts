// node --experimental-transform-types --test tests/aborted-auth.test.ts
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {ApiError, cancelPrivateRequests, request, sessionChangedEvent, sessionExpiredEvent, setExpectedUser} from '../src/shared/http.ts';

for (const status of [401, 409]) {
  for (const cancellation of ['caller', 'session', 'none']) {
    test(`HTTP ${status} with ${cancellation} cancellation during body read`, async t => {
      const sessionEvents: string[] = [];
      const target = new EventTarget();
      for (const name of [sessionExpiredEvent, sessionChangedEvent]) {
        target.addEventListener(name, () => sessionEvents.push(name));
      }
      const previous = Object.getOwnPropertyDescriptor(globalThis, 'window');
      Object.defineProperty(globalThis, 'window', {configurable:true, value:target});
      t.after(() => {
        if (previous) Object.defineProperty(globalThis, 'window', previous);
        else Reflect.deleteProperty(globalThis, 'window');
        setExpectedUser(null);
        cancelPrivateRequests();
      });
      setExpectedUser('alice');
      const caller = new AbortController();
      const code = status === 401 ? 'SESSION_REVOKED' : 'SESSION_CHANGED';
      t.mock.method(globalThis, 'fetch', async (_: string, init: RequestInit) => {
        assert.equal(new Headers(init.headers).get('X-Workspace-User'), 'alice');
        return {ok:false, status, json:async () => {
          if (cancellation === 'caller') caller.abort();
          if (cancellation === 'session') cancelPrivateRequests();
          // Reading a cancelled fetch can reject before parsing a 401, or
          // finish parsing a 409 that was buffered just before cancellation.
          if (status === 401) init.signal?.throwIfAborted();
          return {detail:{code}};
        }};
      });
      await assert.rejects(request('/information-search/workflow/tasks/t/turns/q', {signal:caller.signal}),
        (error: unknown) => cancellation === 'none'
          ? error instanceof ApiError && error.status === status && error.code === code
          : error instanceof DOMException && error.name === 'AbortError');
      assert.deepEqual(sessionEvents, cancellation === 'none'
        ? [status === 401 ? sessionExpiredEvent : sessionChangedEvent] : []);
    });
  }
}
