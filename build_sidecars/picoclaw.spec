# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['..\\scripts\\picoclaw.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('..\\demo_assets\\canned_responses.json', 'demo_assets'),
    ],
    hiddenimports=[
        "openpyxl",
        "openpyxl.styles",
        "openpyxl.utils",
        "openpyxl.writer.excel",
        "docx",
        "docx.oxml",
        "docx.oxml.ns",
        "docx.shared",
        "docx.enum.text",
        "lxml",
        "lxml.etree",
        "lxml._elementpath",
        "pdfplumber",
        "pdfminer",
        "pdfminer.high_level",
        "pypdfium2",
        "PIL",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='picoclaw',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
