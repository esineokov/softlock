import { test } from 'node:test';
import assert from 'node:assert/strict';
import { exitText, flagText, inventoryText, levelTitle, moveText, pretty, reasonText, stepText } from '../words.js';

test('moveText: each kind of label, as a button says it', () => {
  assert.equal(moveText('go hall->kitchen'), 'Go to kitchen');
  assert.equal(moveText('go next_room->ice_beam_room#2'), 'Go to ice beam room (way 2)');
  assert.equal(moveText('open kitchen->cellar'), 'Open the door to cellar');
  assert.equal(moveText('take key in kitchen'), 'Take the key');
  assert.equal(moveText('do pull_lever'), 'Pull lever');
});

test('stepText names the room a step starts in', () => {
  assert.equal(stepText('go hall->kitchen'), 'Go from hall to kitchen');
  assert.equal(stepText('go next_room->ice_beam_room#2'), 'Go from next room to ice beam room (way 2)');
  assert.equal(stepText('open kitchen->cellar'), 'Open the door from kitchen to cellar');
  assert.equal(stepText('take key in kitchen'), 'Take the key in kitchen');
  assert.equal(stepText('do pull_lever'), 'Pull lever');
});

test('a label of another shape is shown exactly as it is', () => {
  for (const label of ['<img src=x onerror=alert(1)>', 'go home', 'take', '', 'open a->b->c', 'do two things']) {
    assert.equal(moveText(label), label);
    assert.equal(stepText(label), label);
  }
});

test('exitText and flagText', () => {
  assert.equal(exitText('kitchen->cellar'), 'the way from kitchen to cellar');
  assert.equal(exitText('a_b->c#3'), 'the way from a b to c (way 3)');
  assert.equal(exitText('nothing'), 'nothing');
  assert.equal(flagText('gate_unlocked'), 'gate unlocked');
  assert.equal(flagText('open:kitchen->cellar'), 'door to cellar open');
  assert.equal(flagText('open:vault'), 'door vault open');
  assert.equal(flagText('open:gate_house<->armory'), 'door between gate house and armory open');
});

test('reasonText: the sentences of the engine, with ids turned into words', () => {
  assert.equal(reasonText('key is spent, but kitchen->garden still needs it'),
    'key is spent, but the way from kitchen to garden still needs it');
  assert.equal(reasonText("flag 'basement_door_stuck' is now set, but refinery_basement->past_red_door needs it unset"),
    'flag “basement door stuck” is now set, but the way from refinery basement to past red door needs it unset');
  assert.equal(reasonText("flag 'alarm' is now set, but gate_house<->armory needs it unset"),
    'flag “alarm” is now set, but the way between gate house and armory needs it unset');
  assert.equal(reasonText('no way back from well_bottom'), 'no way back from well bottom');
  assert.equal(reasonText('after this move the goal can no longer be reached'), 'after this move the goal can no longer be reached');
});

test('inventoryText counts', () => {
  assert.equal(inventoryText([]), '');
  assert.equal(inventoryText(undefined), '');
  assert.equal(inventoryText(['key', 'rope', 'key']), 'key ×2, rope');
  assert.equal(inventoryText(['magic_rope']), 'magic rope');
});

test('levelTitle', () => {
  assert.equal(levelTitle({ name: 'the-well', title: 'The well' }), 'The well');
  assert.equal(levelTitle({ name: 'the-well', title: null }), 'The well');
  assert.equal(levelTitle({ name: 'gen-0007', generated: true }), 'Generated level 7');
  assert.equal(levelTitle({ name: 'gen-0007' }), 'Gen 0007');
  assert.equal(pretty('a_b_c'), 'a b c');
});
