import re
import shutil
import subprocess

gcloud = shutil.which('gcloud')
project = 'dds-treinamentos'
secret = 'orange-events-signing-key'
remote = "python3 -c \"from pathlib import Path; v=dict(line.split('=',1) for line in Path('/home/orangepi/dds-events-api/.env').read_text().splitlines() if '=' in line); print(v['TORRE_SIGNING_KEY'], end='')\""
key = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', 'root@100.106.248.106', remote], check=True, capture_output=True).stdout
if not re.fullmatch(rb'[0-9a-f]{64}', key):
    raise SystemExit('Unexpected signing key format; no changes made')
subprocess.run([gcloud, 'secrets', 'create', secret, '--project='+project, '--replication-policy=automatic', '--data-file=-', '--quiet'], input=key, check=True)
key = None
subprocess.run([gcloud, 'secrets', 'add-iam-policy-binding', secret, '--project='+project, '--member=serviceAccount:dds-admin-sa@dds-treinamentos.iam.gserviceaccount.com', '--role=roles/secretmanager.secretAccessor', '--quiet'], check=True, stdout=subprocess.DEVNULL)
print('Secret created and runtime access granted; key not displayed or saved locally.')
