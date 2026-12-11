# ServiceImpact demo: under two minutes

The local `demo/serviceimpact-demo.webm` is a silent, captioned 1:40 recording of the running application; this script supplies a proposed voiceover and a version suitable for a human-recorded take. Review and add narration before treating it as a final submission. The [official rules](https://relate.devpost.com/rules) cap a submitted video at **two minutes**; aim for 1:45–1:55. The [contest overview](https://relate.devpost.com/) requests a 1–2 minute video. Record original footage and use no unlicensed music or graphics. Make the eventual video accessible to judges without login or payment.

## Before recording

Initialize a fresh local database as described in the README, run `verify_dataset.py`, and launch the read-only Web server. Use a 1440 × 900 viewport, four hops, fit view and Ownership off. A page load automatically runs the PostgreSQL default; use the preset to demonstrate the query. Keep the source evidence and result cards visible. The runbook and owner are simulated, and the outage is a hypothetical scenario.

| Time | Mouse and picture | Spoken narration |
|---|---|---|
| 0:00–0:12 | Show the initial investigation and resource selector. Click **PostgreSQL incident**. | “When an infrastructure resource may be failing, which services should an engineer investigate first? ServiceImpact connects a resource to its declared service dependencies and investigation context.” |
| 0:12–0:28 | Point to `astronomy-db`, four hops, **1 direct / 3 indirect** and the product-catalog result. | “For this PostgreSQL scenario, the bounded graph identifies four potentially affected services: product-catalog directly, and three indirectly. This is potential impact, not confirmed failure.” |
| 0:28–0:43 | Click product-catalog → astronomy-db in the result list. Point to highlighted edge and inspector source location. | “Each arrow means service depends on the next node. The inspector connects this declared relationship to pinned upstream configuration evidence.” |
| 0:43–1:05 | Scroll the results and click frontend → checkout → product-catalog → astronomy-db. Scroll the inspector to show multiple evidence cards. | “Here is a three-hop path. Every highlighted hop corresponds to a stored dependency, with separate companion evidence for the source mapping. Configuration is not observed traffic or proof of causality.” |
| 1:05–1:20 | Select product-catalog; show Owner and PostgreSQL triage Runbook. | “The same investigation brings in the responsible team and a runbook. Both are simulated ServiceImpact demo metadata, not real production assignments or operational instructions.” |
| 1:20–1:35 | Click **Valkey incident**. Point to 1 direct / 2 indirect and cart. | “A second resource uses the same workflow: cart is direct, while checkout and frontend are indirect.” |
| 1:35–1:50 | Point to graph and result cards. | “Relate stores and queries the connected graph with bounded Cypher. Our application reconstructs simple paths, matches companion evidence and presents the investigation. The dataset is a curated Astronomy Shop projection, not a live outage.” |

## Transitions and failure avoidance

Keep transitions as direct clicks with no fabricated screens. Pause after each query so the counts finish updating. Avoid clicking a line intersection: use the result path button or a clear segment. If the inspector has scrolled, return it to the top before recording the next evidence card. Do not inject failures, alter the database, imply indirect services failed, or claim that Relate stores the companion provenance. Re-record any take with a loading state, stale selection or obscured evidence.
