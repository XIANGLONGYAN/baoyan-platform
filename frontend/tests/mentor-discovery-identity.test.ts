import { test } from 'node:test';
import assert from 'node:assert/strict';
import { candidateSchool } from '../src/modules/mentor-discovery/identity.ts';
test('removes only an explicitly repeated department suffix from school identity', () => {
 assert.equal(candidateSchool({school:'Example University Chemistry',department:'Chemistry'}),'ExampleUniversity');
 assert.equal(candidateSchool({school:'Example University',department:'Chemistry'}),'ExampleUniversity');
 assert.equal(candidateSchool({school:'Chemistry',department:'Chemistry'}),'Chemistry');
 assert.equal(candidateSchool({school:'Example University',department:''}),'ExampleUniversity');
});
