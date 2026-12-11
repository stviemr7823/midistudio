import pathlib, subprocess, sys
root=pathlib.Path(sys.argv[1])
for p in sorted(root.rglob('*')):
    if p.is_symlink() or not p.is_file(): continue
    kind=subprocess.check_output(['file','-b',str(p)],text=True)
    if 'Mach-O' not in kind: continue
    print('\nFILE',p.relative_to(root),kind.strip(),flush=True)
    for args in (['otool','-L'],['otool','-l']):
        result=subprocess.run(args+[str(p)],capture_output=True,text=True,check=True)
        print(result.stdout,flush=True)
