from pathlib import Path
import zipfile

root=Path(__file__).parent
with zipfile.ZipFile(root/'windows-agent.zip','w',zipfile.ZIP_DEFLATED) as z:
    for name in ['plugin.json','main.py','agent.txt','panel.html','README.md']:
        z.write(root/name,name)
print('Built windows-agent.zip')
