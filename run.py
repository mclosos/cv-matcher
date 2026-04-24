#!/usr/bin/env python3
"""
CV Matcher — run from project root:
  python run.py
→ http://localhost:8080

PORT env var overrides default (e.g. PORT=9000 python run.py)
"""
import sys, os, logging
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Enable INFO logging so scraper progress is visible in terminal
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
# Suppress verbose urllib3 output
logging.getLogger("urllib3").setLevel(logging.WARNING)

from backend.app import app

# Restore scheduled task after restart
try:
    from scheduler.engine import restore_task_on_startup
    restore_task_on_startup()
except Exception as e:
    print(f"  ⚠ Could not restore scheduled task: {e}")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    print(f"\n🟢  CV Matcher  →  http://localhost:{port}\n")
    print("   Main app :  http://localhost:{port}/")
    print("   ML Playground:  http://localhost:{port}/ml/playground\n")
    app.run(debug=True, port=port, host="127.0.0.1", use_reloader=False)
