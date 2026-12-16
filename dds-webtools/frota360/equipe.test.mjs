import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {validDocuments, duplicateTeam} from './documents.mjs'

test('Aceita veículos antigos e disponíveis',()=>{
 assert.ok(validDocuments({}))
 assert.ok(validDocuments({equipe:''}))
 assert.equal(duplicateTeam([{}, {equipe:''}, {}]),null)
})
test('Valida o código e impede a mesma equipe em dois veículos',()=>{
 assert.ok(validDocuments({equipe:'E3K61'}))
 for(const equipe of [1,'e3k61',' E3K61','E3 K61','<x>']) assert.ok(!validDocuments({equipe}))
 assert.equal(duplicateTeam([{equipe:'E3K61'},{equipe:'E3K61'}]),'E3K61')
 assert.equal(duplicateTeam([{equipe:'E3K61'},{equipe:'E3A59'}]),null)
})
test('O HTML gerado inclui equipe no formulário, tabela e busca',()=>{
 const html=readFileSync(new URL('./.build/index.html',import.meta.url),'utf8')
 assert.equal(html.split("equipe:'Equipe (DDS)'").length-1,2)
 assert.ok(html.includes('x.c,x.equipe,x.chassi'))
 assert.ok(html.includes('const repeated=duplicateTeam(next.rows)'))
})
