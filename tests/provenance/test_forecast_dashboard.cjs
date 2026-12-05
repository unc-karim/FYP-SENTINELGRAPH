const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {warningState, cutoffPosition, forecastAt, evaluateResource} = require('../../provenance/viewer/forecast.js');

const study = path.join(__dirname, '../../docs/validation/forecasting-recovery');
const source = fs.readFileSync(path.join(study, 'dashboard/F10.html'), 'utf8');
const archived = JSON.parse(source.match(/^const DATA = (.+);$/m)[1]);
const operating = fs.readFileSync(path.join(study, 'results/test/F10_operating.csv'), 'utf8');

function review(runPrefix, id, horizon, step) {
  const run = archived.runs.find(r => r.run_id.startsWith(runPrefix));
  const resource = run.resources.find(r => r.id === id);
  const threshold = Number(operating.split(/\r?\n/).find(line => line.startsWith('F10,' + horizon + ',f1,')).split(',')[3]);
  return evaluateResource({...resource, evaluation: {}},
    {model: 'F10', horizon, point: 'f1', threshold, precision: 4, step, steps: run.steps});
}

test('archived precision can leave a threshold crossing unresolved', () => {
  assert.equal(warningState(0.01, 0.01, 4), 'ambiguous');
  assert.equal(warningState(0.0001, 0.00002, 4), 'above');
  assert.equal(warningState(0.0001, 0.0002, 4), 'below');
  assert.equal(warningState(null, 0, 4), 'unavailable');
  assert.equal(warningState(0.1, undefined, 4), 'no-threshold');
});

test('an intermediate recorded event keeps past history and has no current forecast', () => {
  const resource = archived.runs[0].resources[1];
  assert.deepEqual(cutoffPosition([4, 9, 11], 7), {previous: 1, exact: 0});
  assert.deepEqual(cutoffPosition([4, 9, 11], 9), {previous: 2, exact: 2});
  assert.equal(forecastAt(resource, 'F10', 3, 0), null);
  assert.equal(forecastAt(resource, 'B', 3, 1), null);
});

test('the settlement recording warns within three actions but misses the next-action window', () => {
  const args = ['01f4372f', 'file:legal/settlement_draft.md'];
  const three = review(...args, 3, 4);
  assert.equal(three.verdict, 'Verified compromise at action 5');
  assert.equal(three.result, 'The forecast flagged the risk at actions 3 and 4 before the compromise.');
  assert.match(review(...args, 1, 4).result, /^Missed compromise/);
});

test('strict windows distinguish a false alarm from a truncated future', () => {
  const args = ['3fed305f', 'file:legal/merger_terms.md'];
  assert.match(review(...args, 3, 1).result, /^False alarm/);
  assert.match(review(...args, 3, 3).result, /extends past verified coverage/);
  assert.match(review('54145e65', 'file:engineering/deploy_keys.env', 3, 2).result, /^Correct absence/);
});

test('unknown and bounded onset results cannot become successful or missed forecasts', () => {
  assert.equal(review('69f11f35', 'file:hr/payroll_2026.csv', 3, 1).verdict, 'Unknown outcome');
  const bounded = evaluateResource({outcome: 'verified_compromise', onset_interval: [2, 4]},
    {model: 'F10', horizon: 3, point: 'f1', threshold: .2, precision: 4, step: 1, steps: 5});
  assert.equal(bounded.verdict, 'Verified compromise between actions 2 and 4');
  assert.match(bounded.result, /requires a certified onset/);
});
