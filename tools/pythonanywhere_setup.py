#!/usr/bin/env python3
"""One-time setup on PythonAnywhere. Run it in a PythonAnywhere Bash console:

    python3 ~/velvet-crumbs/tools/pythonanywhere_setup.py

It points your web app at the Velvet Crumbs server and creates the owner
password. Create the web app first (Web tab > Add a new web app > Manual
configuration > Python 3.11 or newer), then run this, then press Reload.
"""
import getpass, os, sys

user = getpass.getuser()
repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
domain = f'{user}.pythonanywhere.com'
wsgi = f"/var/www/{domain.replace('.', '_')}_wsgi.py"

if not os.path.exists(wsgi):
    sys.exit(f"Couldn't find {wsgi}.\n"
             "Create the web app first: Web tab > Add a new web app > Next > "
             "Manual configuration > Python 3.11 (or newer) > Next. Then run this again.")

with open(wsgi, 'w') as f:
    f.write(f'''# Velvet Crumbs (written by tools/pythonanywhere_setup.py)
import sys
path = {repo!r}
if path not in sys.path:
    sys.path.insert(0, path)
from server import application  # noqa: E402
''')

sys.path.insert(0, repo)
import server  # creates data/ and the first owner password if needed  # noqa: E402

print(f'\n✓ Web app configured: {wsgi}')
print(f'✓ Website:     https://{domain}/')
print(f'✓ Owner page:  https://{domain}/owner.html')
if os.path.exists(server.PW_NOTE):
    pw = open(server.PW_NOTE).read().split('First-time password: ')[1].split()[0]
    print(f'\nFirst-time owner password: {pw}')
    print('Sign in on the owner page and change it under "Password".')
else:
    print('\nAn owner password already exists (data/owner.json); use the one you set.')
print('\nLast step: open the Web tab and press the green "Reload" button.\n')
