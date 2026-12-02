// Run: node scripts/sheets/test_dip_calc.js
const assert = require('assert');
const m = require('./NickConfigExport.gs');
const pt = [['file_name', 'type', 'dip_func', 'well_diameter', 'well_depth', 'dip_btm'],
  ['v4.json', 'singleton', 'cylinder', 16.6, 45, '']];
const dr = [['drawer', 'stop_name', 'position_mm', 'is_pipetting_stop'], ['plate1', 'in', 50, 'yes']];
const sl = [['slot', 'x', 'y', 'z', 'plate_file', 'rim_z'], ['s1', 10, 20, 5, 'v4.json', 70], ['s2', 10, 40, 5, 'v4.json', '']];
const run = rows => m.buildLocations_('t', [['name', 'slot', 'start_ul', 'dip_top', 'dip_func', 'immersion_mm']].concat(rows), dr, pt, sl);

let r = run([['A', 's1', 2000, '', '', ''], ['B', 's1', 'bottom', '', '', ''], ['G', 's1', 2000, '', '', 5]]);
assert.deepStrictEqual(r.errors, []);
const p = Object.fromEntries(JSON.parse(r.json).plates.map(x => [x.name, x]));
assert.strictEqual(p.A.dip_top, 107.8);   // 115 - 2000/216.4 + 2
assert.strictEqual(p.A.dip_btm, 114);     // 115 - 1
assert.strictEqual(p.B.dip_top, 114);     // bottom: start at the floor
assert.strictEqual(p.G.dip_top, 110.8);   // immersion override
assert.ok(!('start_ul' in p.A) && !('rim_z' in p.A));
assert.ok(run([['C', 's1', 100000, '', '', '']]).errors[0].includes('more than'));
assert.ok(run([['D', 's2', 500, '', '', '']]).errors[0].includes('rim_z'));
assert.ok(run([['E', 's1', 500, 3, '', '']]).errors[0].includes('must be blank'));
console.log('ok');
