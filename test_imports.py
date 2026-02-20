import sys, traceback
sys.path.insert(0, r'E:\AI\QIN\qin_pipeline')

tests = [
    ("newspaper3k", "from newspaper import Article; print('  newspaper3k OK')"),
    ("qyr_translator", "from modules.qyr_translator import QyrTranslator; print('  QyrTranslator OK')"),
    ("visual_engineer", "from modules.visual_engineer import VisualEngineer; print('  VisualEngineer OK')"),
    ("chatterbox_exporter", "from modules.chatterbox_exporter import ChatterboxExporter; print('  ChatterboxExporter OK')"),
    ("sadtalker_runner", "from modules.sadtalker_runner import SadTalkerRunner; print('  SadTalkerRunner OK')"),
]

all_ok = True
for name, code in tests:
    try:
        exec(code)
    except Exception as e:
        print(f"  FAIL {name}: {e}")
        traceback.print_exc()
        all_ok = False

print()
print("=== ALL OK ===" if all_ok else "=== FAILURES ABOVE ===")
