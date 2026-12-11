from pathlib import Path
import subprocess
root = Path(SPECPATH)
prefix = Path(subprocess.check_output(["brew", "--prefix"], text=True).strip())
binaries = []
for rel in ("bin/fluidsynth", "bin/ffmpeg", "lib/libfluidsynth.dylib"):
    p = prefix / rel
    if not p.is_file():
        raise RuntimeError(f"Required native component missing: {p}")
    binaries.append((str(p), str(Path(rel).parent)))
datas = [(str(root / "midi_studio/data/fonts" / name), "midi_studio/data/fonts") for name in ("NotoMusic-Regular.ttf", "OFL.txt")]
datas.append((str(root / "midi_studio/data/review_boot.txt"), "midi_studio/data"))
a = Analysis(["midi_studio/main.py"], pathex=[str(root)], binaries=binaries, datas=datas,
             hiddenimports=["OpenGL.platform.darwin", "midi_studio.render.ladspa_worker"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MIDI Studio", console=True,
          target_arch="arm64", strip=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="MIDI Studio")
app = BUNDLE(coll, name="MIDI Studio.app", bundle_identifier="com.midistudio.app",
             info_plist={"NSHighResolutionCapable": True})
