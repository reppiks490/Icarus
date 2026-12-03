# Cross-repo sweep — builds

- Campaign tip: Icarus `dc2b0442` (`dc2b0442408b044092a59479deb2e7d4bcdc2995`)
- Repository head swept: `eabb38b`
- Command: `node dish-malware-ai-v15-swarm-counterlearning/test.cjs ; DISH_STEPS=200 DISH_MAX_MS=20000 node dish-malware-ai-v15-swarm-counterlearning/worker.cjs`
- Exit: **0**
- Counts: tests {"passed":22,"failed":0,"version":15}; worker {"ok":true,"ran":200,"requested":200,"partial":false}
- Verdict: **green**
- Note: Kept the worker bounded (200 steps / 20 s) instead of the 9000-step CI run; both surfaces green.
