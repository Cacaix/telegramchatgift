#!/usr/bin/env python3
"""Produce just the authored Lottie JSON required by the V6 live renderer."""
from pathlib import Path
import sys
import json
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tlottie-experiment'))
from make_scenes import variant
folder=root/'tlottie-experiment'/'.generated'/'v6-assets'
folder.mkdir(parents=True,exist_ok=True)
p=folder/'06-moon.json'
p.write_text(json.dumps(variant('06-moon'),separators=(',',':'))+'\n',encoding='utf-8')
print(f'local authored Lottie JSON: {p.name}, {p.stat().st_size} bytes (no output frames)')
