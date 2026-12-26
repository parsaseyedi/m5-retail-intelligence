"""Conservative local publication check, not a comprehensive secret scanner."""
import argparse
import re
import subprocess
from pathlib import Path
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[1]
ROOT_FILES={'.gitignore','.dockerignore','.env.example','pyproject.toml','compose.yaml','compose.stack.yaml','compose.ci.yaml','Dockerfile','Makefile','README.md','LICENSE','LICENSE.md','requirements.lock.txt','requirements.linux.lock.txt','data/README.md','.streamlit/config.toml','.github/workflows/ci.yml'}

def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)

def split(data):
    return [x.decode('utf-8',errors='strict') for x in data.split(b'\0') if x]

def allowed(name):
    p=Path(name)
    if name in ROOT_FILES: return True
    if name.startswith(('src/','scripts/','tests/','ci/','app/','dbt/','data/fixtures/','docs/')):
        if any(part in ('__pycache__','target','dbt_packages','logs','.pytest_cache','.ruff_cache') for part in p.parts): return False
        if (p.name=='profiles.yml' and name!='ci/profiles.yml') or p.name.startswith('.env'): return False
        suffix=p.suffix.lower()
        if name.startswith('data/fixtures/'): return suffix in ('.csv','.sql','.json','.md','.yml','.yaml')
        if name.startswith('docs/'): return suffix in ('.md','.svg','.png','.jpg','.jpeg','.webp','.csv') and (suffix!='.csv' or name in ('docs/results/validation_summary.csv','docs/results/holdout_summary.csv'))
        return suffix in ('.py','.sql','.yml','.yaml','.json','.toml','.md','.sh','.ps1')
    return False

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--stage',action='store_true'); a=p.parse_args()
    tracked=split(git('ls-files','-z')); untracked=split(git('ls-files','--others','--exclude-standard','-z'))
    invalid=[n for n in tracked if not allowed(n)]
    if invalid: raise SystemExit('Review tracked unexpected files before publication: '+', '.join(invalid))
    for path in ('.env','data/raw/calendar.csv','.venv/pyvenv.cfg','artifacts/example.npz','dbt/profiles.yml'):
        if subprocess.run(['git','check-ignore','-q',path],cwd=ROOT).returncode!=0: raise SystemExit('Not ignored: '+path)
    # Check historical paths as well; do not rewrite history automatically.
    hist=split(git('log','--all','--name-only','--format=','-z'))
    suspicious=[n.strip('\n') for n in hist if n.strip('\n') and not allowed(n.strip('\n'))]
    if suspicious: raise SystemExit('Review unexpected historical paths before publication: '+', '.join(sorted(set(suspicious))[:20]))
    secret=dotenv_values(ROOT/'.env').get('POSTGRES_PASSWORD','') or ''
    candidates=sorted(set(tracked+[n for n in untracked if allowed(n)]))
    def check_bytes(n,data):
        if len(data)>10*1024**2: raise SystemExit('File exceeds 10 MiB review limit: '+n)
        if secret and len(secret)>=8 and secret!='change_me_local' and secret.encode() in data: raise SystemExit('Current database password found in '+n)
        if re.search(rb'-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----',data): raise SystemExit('Private key marker in '+n)
    for n in candidates:
        path=ROOT/n
        if path.is_file(): check_bytes(n,path.read_bytes())
        elif n in tracked: raise SystemExit('Tracked file missing; review deletion: '+n)
    # Also inspect index contents, not only the working tree.
    for n in tracked: check_bytes(n,git('show',':'+n))
    skipped=[n for n in untracked if not allowed(n)]
    if skipped: print('Untracked files excluded from release:', ', '.join(skipped[:25]))
    if a.stage:
        for start in range(0,len(candidates),50): git('add','--',*candidates[start:start+50])
        print('Curated files staged. Review git diff --cached --stat and git diff --cached before commit.')
    print('Local path, size, current-password and private-key-marker checks passed. Historical secret contents are not exhaustively scanned.')

if __name__=='__main__': main()
