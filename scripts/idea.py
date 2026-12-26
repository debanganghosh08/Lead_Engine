"""Add or update one idea: python scripts/idea.py ID PARENT SCORE STATUS "claim" "evidence" """
import json, sys, time
i, parent, score, status, claim, ev = sys.argv[1:7]
g = json.load(open("IDEAS.json", encoding="utf-8"))
n = next((x for x in g["nodes"] if x["id"] == i), None)
if not n:
    g["nodes"].append(n := {"id": i})
n |= {"parent": None if parent == "-" else parent, "claim": claim, "evidence": ev, "score": float(score), "status": status, "when": time.strftime("%Y-%m-%d %H:%M")}
json.dump(g, open("IDEAS.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
