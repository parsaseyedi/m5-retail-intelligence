"""Exercise all five real database-backed pages through Streamlit AppTest."""
import sys
from pathlib import Path
from streamlit.testing.v1 import AppTest

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'app'))
paths=[root/'app'/'Home.py',*sorted((root/'app'/'pages').glob('*.py'))]
for path in paths:
    print(f'Testing {path.name}...',flush=True)
    app=AppTest.from_file(str(path),default_timeout=240).run()
    if len(app.exception):
        raise RuntimeError(f'{path.name}: {app.exception[0].message}')
    if len(app.error):
        raise RuntimeError(f'{path.name}: {app.error[0].value}')
    if len(app.title)==0 or len(app.get('plotly_chart'))+len(app.dataframe)==0:
        raise RuntimeError(f'{path.name}: expected dashboard content missing')
    if path.name.startswith('2_'):
        app.sidebar.radio[0].set_value('holdout').run()
        if len(app.exception) or len(app.error) or len(app.get('plotly_chart'))==0:
            raise RuntimeError('Holdout dashboard smoke test failed')
    print(f'PASS {path.name}',flush=True)
print('PHASE 9 APPLICATION SMOKE TESTS PASSED',flush=True)
