import subprocess, sys

pkgs = ["newspaper3k", "lxml_html_clean"]
for pkg in pkgs:
    print(f"Installing {pkg}...")
    r = subprocess.run([sys.executable, "-m", "pip", "install", pkg],
                       capture_output=True, text=True)
    print(r.stdout[-2000:] if r.stdout else "(no stdout)")
    if r.stderr:
        print("STDERR:", r.stderr[-1000:])
    print("Exit:", r.returncode)

# Verify
try:
    from newspaper import Article
    print("\nnewspaper3k IMPORT OK")
except ImportError as e:
    print(f"\nnewspaper3k IMPORT FAILED: {e}")
