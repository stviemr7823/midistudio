#!/usr/bin/env python3
"""Inspect deployment targets and execute native audio from the app bundle."""
import ctypes, os, pathlib, re, subprocess, sys, tempfile
app = pathlib.Path(sys.argv[1]).resolve(strict=True)
report = pathlib.Path(sys.argv[2]).read_text()
errors = []
count = 0

def version(v):
    parts = tuple(map(int,v.split('.')))
    return (parts + (0,0,0))[:3]

for block in report.split('\nFILE ')[1:]:
    label = block.splitlines()[0]
    count += 1
    # Only deployment fields, never the SDK version.
    targets = re.findall(r'^\s*minos\s+(\d+(?:\.\d+)*)\s*$',block,re.M)
    for legacy in re.finditer(r'cmd LC_VERSION_MIN_MACOSX\s*\n\s*cmdsize\s+\d+\s*\n\s*version\s+(\d+(?:\.\d+)*)',block):
        targets.append(legacy.group(1))
    print('TARGET',label,targets,flush=True)
    if not targets or any(version(x) > (15,0,0) for x in targets):
        errors.append('Unknown or excessive deployment target: '+label)
    for dep in re.findall(r'^\s*(/\S.*?)\s+\(compatibility version',block,re.M):
        if not dep.startswith(('/usr/lib/','/System/Library/')):
            errors.append('External absolute dependency: '+dep)
if not count: errors.append('Empty Mach-O inventory')

# Match the application's frozen paths (PyInstaller uses Contents/Frameworks
# as its bundle base; Resources may contain corresponding symlinks).
base = app / 'Contents/Frameworks'
env = {k:v for k,v in os.environ.items() if not k.startswith(('DYLD_','PYTHON')) and k not in ('VIRTUAL_ENV','HOMEBREW_PREFIX','HOMEBREW_CELLAR')}
env['PATH'] = '/usr/bin:/bin:/usr/sbin:/sbin'
with tempfile.TemporaryDirectory(prefix='mac03-audio-') as tmp:
    env['HOME'] = tmp
    for rel, args in [('bin/fluidsynth',['--version']),('bin/ffmpeg',['-version']),('bin/ffmpeg',['-hide_banner','-encoders'])]:
        p = base / rel
        try:
            p.resolve(strict=True).relative_to(app)
            r = subprocess.run([str(p),*args],cwd=tmp,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=30)
            print('COMMAND',rel,args,'EXIT',r.returncode,flush=True)
            if args == ['-hide_banner','-encoders']:
                matches = [x for x in r.stdout.splitlines() if 'libmp3lame' in x]
                print('\n'.join(matches),flush=True)
                if not matches: errors.append('libmp3lame encoder absent')
            else: print(r.stdout,flush=True)
            if r.returncode: errors.append('Command failed: '+rel)
        except Exception as e: errors.append(f'{rel}: {e}')
    # Run a separate Python process to isolate native load errors/crashes.
    lib = base / 'lib/libfluidsynth.dylib'
    code = """import ctypes, sys
lib = ctypes.CDLL(sys.argv[1])
lib.fluid_version_str.restype = ctypes.c_char_p
print('FluidSynth library version:', lib.fluid_version_str().decode(), flush=True)
lib.new_fluid_settings.restype = ctypes.c_void_p
lib.delete_fluid_settings.argtypes = [ctypes.c_void_p]
lib.new_fluid_synth.argtypes = [ctypes.c_void_p]
lib.new_fluid_synth.restype = ctypes.c_void_p
lib.delete_fluid_synth.argtypes = [ctypes.c_void_p]
s = lib.new_fluid_settings()
if not s: raise RuntimeError('settings allocation failed')
try:
    synth = lib.new_fluid_synth(s)
    if not synth: raise RuntimeError('synth allocation failed')
    lib.delete_fluid_synth(synth)
finally: lib.delete_fluid_settings(s)
print('NATIVE SYNTH LIFECYCLE PASS', flush=True)
"""
    try:
        lib.resolve(strict=True).relative_to(app)
        r = subprocess.run([sys.executable,'-I','-c',code,str(lib)],cwd=tmp,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=30)
        print('CTYPES EXIT',r.returncode,r.stdout,flush=True)
        if r.returncode: errors.append('FluidSynth library load/lifecycle failed')
    except Exception as e: errors.append(f'FluidSynth library: {e}')
print('MACH-O ENTRIES',count,flush=True)
for error in errors: print('FAIL',error,flush=True)
print('MAC03 NATIVE PROBE', 'FAIL' if errors else 'PASS',flush=True)
sys.exit(bool(errors))
