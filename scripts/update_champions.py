"""Refresh backend/champion_keys.json (display name -> Data Dragon icon key). Run only when bumping the version.

Usage: .venv\\Scripts\\python.exe scripts\\update_champions.py 16.24.1
"""

import json
import sys
from pathlib import Path
from urllib.request import urlopen

version = sys.argv[1]
with urlopen(f"https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/champion.json", timeout=20) as response:
    data = json.load(response)["data"]
out = Path(__file__).resolve().parent.parent / "backend" / "champion_keys.json"
keys = {champion["name"]: key for key, champion in sorted(data.items())}
out.write_text(json.dumps({"version": version, "keys": keys}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print(f"{len(keys)} champions written to {out.name}")
