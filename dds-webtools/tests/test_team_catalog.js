const assert = require('node:assert/strict');
const { test } = require('node:test');
const { parse } = require('../monitor/static/team-catalog-data.js');
const { display } = require('../monitor/static/team-catalog-data.js');
const { sameValue } = require('../monitor/static/team-catalog-data.js');
const row = ['E2146 ', '4600026988', 'BSCRZA', 'Ampere', '', ' CA 010', 'NR-10',
  '(46) 99927-0775', 'Pessoa Um', 'Pessoa Dois', 'TRACKSOLID', '', 'SDV2D94\u00a0', 'OK'].join('\t');

test('preserva colunas vazias, telefones, horários e os dois integrantes', () => {
  const [item] = parse(row);
  assert.equal(item.vehicle, 'E2146');
  assert.equal(item.workSchedule, '');
  assert.equal(item.tablet, 'CA010');
  assert.equal(item.tabletPhone, '(46) 99927-0775');
  assert.deepEqual(item.members, ['Pessoa Um', 'Pessoa Dois']);
  assert.equal(item.vehicleBlock, '');
  assert.equal(item.licensePlate, 'SDV2D94');
  assert.equal(item.insurance, 'OK');
});
test('aceita cabeçalho e CRLF sem perder a última coluna vazia', () => {
  const result = parse('VEÍCULO\tContrato\r\n' + row.replace(/OK$/, '') + '\r\n');
  assert.equal(result.length, 1);
  assert.equal(result[0].insurance, '');
});
test('rejeita linhas incompletas e veículos repetidos antes de revisar', () => {
  assert.throws(() => parse('E2146\tcontrato'), /14 colunas/);
  assert.throws(() => parse(row + '\n' + row), /repetido/);
  assert.throws(() => parse(''), /pelo menos/);
});
test('dado ausente não vira remoção confirmada nem valor inventado', () => {
  const [item] = parse(['E3929', '4600026988', '', 'PARADA', '', '', '', '', '', '', 'TRACKSOLID', '', 'BDO6E23', 'OK'].join('\t'));
  assert.deepEqual(item.members, []);
  assert.equal(item.tablet, '');
  assert.equal(item.city, 'PARADA');
});
test('não identificado fica como dado insuficiente', () => {
  const [item] = parse(row.replace('Pessoa Dois', 'NÃO IDENTIFICADO'));
  assert.deepEqual(item.members, ['Pessoa Um']);
});
test('horário estruturado nunca aparece como object Object', () => {
  assert.equal(display({start: '08:00', end: '18:00'}), '08:00 às 18:00');
  assert.equal(display({unknown: {value: 'x'}}), '');
  assert.equal(display(null), '');
  assert.equal(display({days: [{dayOfWeek: 1, isRestDay: true}, {dayOfWeek: 2, entry1: '08:00', exit1: '12:00', entry2: '14:00', exit2: '18:00'}]}),
    'Seg: folga · Ter: 08:00–12:00 / 14:00–18:00');
});
test('a comparação destaca troca de agência e normaliza apenas apresentação', () => {
  assert.equal(sameValue('agency', ' BSCIRT ', 'bscirt'), true);
  assert.equal(sameValue('agency', 'BSCIRT', 'BSCCEL'), false);
});
test('a formação não muda apenas pela ordem e a matrícula ausente é uma diferença', () => {
  const people = [{fullName:'Pessoa Um', registration:'1'}, {fullName:'Pessoa Dois', registration:'2'}];
  assert.equal(sameValue('electricians', people, [...people].reverse()), true);
  assert.equal(sameValue('electricians', [{fullName:'Pessoa Um', registration:''}], [people[0]]), false);
});
