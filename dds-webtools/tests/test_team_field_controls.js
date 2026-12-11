const {test} = require('node:test');
const assert = require('node:assert/strict');
const {plate, yesNo} = require('../monitor/static/team-field-controls.js');

test('placa antiga e Mercosul são formatadas ao digitar ou colar', () => {
  for (const [input, expected] of [['abc1234', 'ABC-1234'], ['abc-1234', 'ABC-1234'], ['abc1d23', 'ABC1D23'], [' sDv 2d94 ', 'SDV2D94'], ['', ''], ['ab', 'AB'], ['abc1', 'ABC-1']]) assert.equal(plate(input), expected);
});
test('máscara mantém apenas as sete posições válidas da placa', () => {
  assert.equal(plate('123abc!1234567'), 'ABC-1234');
  assert.equal(plate('ABC1D23resto'), 'ABC1D23');
});
test('seguro e bloqueio distinguem não informado de Não e preservam textos antigos', () => {
  assert.equal(yesNo('insurance', 'OK'), 'Sim');
  assert.equal(yesNo('insurance', 'não'), 'Não');
  assert.equal(yesNo('vehicleBlock', false), 'Não');
  assert.equal(yesNo('vehicleBlock', true), 'Sim');
  assert.equal(yesNo('insurance', ''), '');
  assert.equal(yesNo('insurance', 'Pendente'), 'Pendente');
  assert.equal(yesNo('vehicleBlock', 'OK'), 'OK');
});
