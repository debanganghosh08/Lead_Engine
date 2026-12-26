"""All Overture blocks touching India, big cities first. Safe to stop and start again."""
import asyncio
import time
from lead_engine.bulk import overture as o
C = dict(kochi=(76.3, 9.98), pune=(73.85, 18.52), jaipur=(75.8, 26.9), kolkata=(88.36, 22.57), ahmedabad=(72.57, 23.02), bengaluru=(77.59, 12.97),
         hyderabad=(78.47, 17.4), chennai=(80.25, 13.05), delhi=(77.2, 28.6), mumbai=(72.88, 19.08))
pri = [(x - .12, y - .12, x + .12, y + .12) for x, y in C.values()]
for i in range(200):
    try:
        asyncio.run(o.load(only_files={12, 14}, priority=pri, say=lambda s: print(time.strftime("%H:%M:%S"), s, flush=True)))
        break
    except Exception as e:                        # a dropped connection: wait, then go on from the next missing block
        print("stopped:", e, flush=True)
        if "refused" in str(e):
            raise
        time.sleep(30)
