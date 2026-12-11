"""Local UI fixture using real templates/assets and in-memory API responses only.

Run from the repository: .\dds-webtools\.venv\Scripts\python.exe
    dds-webtools/tests/fixtures/preview_team_form.py
"""
import re
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from jinja2 import Environment, FileSystemLoader

WEBTOOLS = Path(__file__).resolve().parents[2]
environment = Environment(loader=FileSystemLoader(WEBTOOLS / 'templates'), autoescape=True)
MOCK = r'''
<script>
window.__previewWrites = [];
const team = {teamKey:'E2146',displayName:'E2146',teamType:'STC',active:true,
  contract:'4600026988',agency:'BSCRZA',city:'Ampére',tracker:'TRACKSOLID',licensePlate:'ABC1D23',insurance:'Sim',vehicleBlock:'Não',
  workSchedule:'Seg: folga · Ter/Qua/Qui/Sex/Sáb: 07:00–12:00 / 13:00–17:00',
  members:['MARCOS RUDIEI RIBEIRO DUARTE','MAICON LUCAS SILVEIRA'],motorista:'MARCOS RUDIEI RIBEIRO DUARTE',coringas:[],
  equipment:{tablet:{identifier:'CA010',summary:'CA010',phoneNumber:'(46) 99927-0775'},cameraCopel:{summary:"{'serial': ''}",serial:''},cameraVeicular:{summary:"{'identifier': ''}",identifier:''}}};
const item = {equipe:'E2146',teamKey:'E2146',teamType:'STC',estado:'ABERTO',members:team.members};
window.monitorState = {getEmpresa:()=> 'ChicoEletro',getCurrentSector:()=> 'OFICINA',getViewMode:()=> 'active',findItem:()=>item,reload:async()=>{}};
const details = {empresa:'ChicoEletro',team,turno:{empresa:'ChicoEletro',teamKey:'E2146',estado:'ABERTO'},equipmentHistory:[],meta:{teamDocExists:true,turnoDocExists:true},ddsHistory:[]};
const originalFetch = window.fetch.bind(window);
window.fetch = async (url, options={}) => {
  if (String(url).startsWith('/static/')) return originalFetch(url, options);
  let response;
  if (options.method && options.method!=='GET') {
    window.__previewWrites.push({url,body:options.body});
    if (url==='/api/team-form' && options.method==='PUT') {
      Object.assign(team,JSON.parse(options.body).team); response={...details,team};
    } else throw new Error('A prévia bloqueia esta operação.');
  } else if (String(url).includes('/details?')) response=details;
  else if (String(url).includes('/daily?')) response={daily:{services:[]}};
  else if (String(url).includes('/mensagens/threads')) response={threads:[]};
  else if (String(url).includes('/teams/catalog')) response={items:[]};
  else throw new Error('Fonte não disponível nesta prévia local: '+url);
  return {ok:true,status:200,json:async()=>structuredClone(response)};
};
</script>
<script src="/static/team-field-controls.js"></script>
<script src="/static/city-autocomplete.js"></script>
<script src="/static/team-form.js"></script>
<script src="/static/team-catalog-data.js"></script>
<script src="/static/team-catalog.js"></script>
<script src="/static/team-form-tabs.js"></script>
<script>window.__previewReady=window.teamForm.openTeamForm('E2146').then(()=>{document.getElementById('teamFormSubtitle').textContent='Prévia local · dados de teste · sem acesso ao Firebase';});</script>
'''


def preview_html():
    markup = environment.get_template('index.html').render(app_title='Prévia do formulário', app_version='form-layout-preview',
        page_mode='active',page_title='Prévia local',has_permission=lambda area:False,user_email='')
    markup = re.sub(r'<script\b[^>]*>.*?</script>', '', markup, flags=re.S|re.I)
    markup = re.sub(r'<link\b[^>]*(?:fonts\.googleapis|fonts\.gstatic)[^>]*>', '', markup, flags=re.I)
    return markup.replace('</body>', MOCK + '</body>')


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEBTOOLS / 'monitor'), **kwargs)

    def do_GET(self):
        if self.path.split('?')[0] in ('/', '/index.html'):
            payload = preview_html().encode('utf-8')
            self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Content-Length',str(len(payload))); self.send_header('Cache-Control','no-store')
            self.end_headers(); self.wfile.write(payload)
        elif self.path.startswith('/static/'):
            super().do_GET()
        else:
            self.send_error(404)


if __name__ == '__main__':
    print('Prévia local com dados simulados: http://127.0.0.1:8772', flush=True)
    ThreadingHTTPServer(('127.0.0.1', 8772), Handler).serve_forever()
