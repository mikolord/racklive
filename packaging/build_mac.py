from pathlib import Path
import sys, subprocess as sp, tempfile, plistlib
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from rackd import rdinstall
def run(*args): sp.run(args,check=True)
with tempfile.TemporaryDirectory() as tmp:
    app=Path(tmp)/'Rack Live Agent.app'
    res=app/'Contents/Resources'
    bin=app/'Contents/MacOS'
    res.mkdir(parents=True)
    bin.mkdir()
    (app/'Contents/Info.plist').write_bytes(plistlib.dumps(dict(CFBundleIdentifier='ru.racklive.AgentSetup',CFBundleName='Rack Live Agent',CFBundleExecutable='Setup',CFBundleIconFile='Agent',CFBundlePackageType='APPL',CFBundleVersion='1',CFBundleShortVersionString='1.0',LSMinimumSystemVersion='12.0')))
    icons=Path(tmp)/'Agent.iconset'
    icons.mkdir()
    for size in (16,32,128,256,512):
        for scale in (1,2):
            run('sips','-Z',str(size*scale),root/'web/icon-512.png','--out',icons/f"icon_{size}x{size}{'@2x' if scale==2 else ''}.png")
    run('iconutil','-c','icns',icons,'-o',res/'Agent.icns')
    script=rdinstall.install_sh('BASE_PLACEHOLDER','CODE_PLACEHOLDER')
    script=script.replace("BASE='BASE_PLACEHOLDER'",'BASE="$1"').replace("CODE='CODE_PLACEHOLDER" + "'",'IFS= read -r CODE')
    assert 'PLACEHOLDER' not in script
    (res/'install.sh').write_text(script)
    run('bash','-n',res/'install.sh')
    targets=[]
    for arch in ['arm64','x86_64']:
        targets.append(Path(tmp)/arch)
        run('swiftc','-target',arch+'-apple-macos12.0','-framework','AppKit',root/'packaging/RackLiveSetup.swift','-o',targets[-1])
    run('lipo','-create',*targets,'-output',bin/'Setup')
    run('codesign','-s','-','--force',app)
    run('codesign','--verify','--strict',app)
    run('ditto','-c','-k','--norsrc','--keepParent',app,root/'web/RackLiveAgent.zip')
import zipfile
with zipfile.ZipFile(root/'web/racklive-ssh-mac.zip','w') as archive:
    entry=zipfile.ZipInfo('Rack Live SSH.command')
    entry.create_system=3
    entry.external_attr=0o100755 << 16
    archive.writestr(entry,(root/'web/racklive-ssh.command').read_bytes())
