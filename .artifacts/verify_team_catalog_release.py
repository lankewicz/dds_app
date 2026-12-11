from concurrent.futures import ThreadPoolExecutor
import requests

base = 'https://chicoeletro.web.app'
version = '158e634df848'
checks = {
    '/monitor': ['team-catalog-create.js', version],
    '/static/team-catalog.js': ['Nova equipe', 'Maximizar', 'Editar manualmente'],
    '/static/team-orange-review.js': ['Como ficará', 'Preencher diferenças com Orange Pi', 'Manter atual'],
    '/static/team-catalog-create.js': ['Cadastrar equipe no Firebase', '/api/teams/catalog'],
    '/static/js/monitor_feed.js': ['Abertura de turno', 'Fechamento de turno', 'Início de intervalo', 'Fim de intervalo', '<th>Evento</th>'],
}
def verify(item):
    path, expected = item
    response = requests.get(base + path, params={'v': version}, timeout=60)
    response.raise_for_status()
    for value in expected:
        assert value in response.text, (path, value)
    return path + ': OK'
with ThreadPoolExecutor(max_workers=5) as pool:
    for result in pool.map(verify, checks.items()):
        print(result)
response = requests.post(base + '/api/teams/catalog', json={}, timeout=90)
assert response.status_code == 401, response.status_code
print('Inclusão sem login: bloqueada com 401')
