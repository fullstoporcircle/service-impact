# Competition delivery checklist

Checked against the [official rules](https://relate.devpost.com/rules) and [competition overview](https://relate.devpost.com/) on 2026-12-10. Rules supersede the overview where they conflict. Verify again immediately before submitting.

**Deadline:** 2026-12-11 18:00 PST = 2026-12-12 10:00 Asia/Shanghai. Register and submit via Devpost before the deadline; submission and project start must be within the contest period.

| Requirement | Status / action |
|---|---|
| Title, description, use case and connections | Draft in this document; owner must review and submit. |
| Meaningful Relate use | Implemented: embedded Python API, Cypher and persistent graph; verified by tests. |
| Public GitHub repository | **Unverified / owner action.** Publish only after review; do not assume the current workspace is public. |
| GitHub topic `relate` | **Unverified / owner action.** Required through judging and winner announcement; `relate-neo4j-hackathon` is recommended. |
| Setup and run instructions | README present; fresh initialization and snapshot validation tested locally. |
| Inspectable persistent Relate store | `demo/astronomy-relate-store.zip` prepared and extracted copy verified. Owner must include it in the public repository. |
| Demo | Rules allow video up to 2 minutes or a working demo; contest overview asks for a 1–2 minute video. The local demo video `demo/serviceimpact-demo-final.mp4` is approximately 1:50 and has no audio. A public, no-login/no-payment link has not been verified. |
| Relate, third-party and significant AI-tool disclosure | Draft below; owner must confirm actual contribution history, tools and license rights. |
| New/original work and eligibility | **Owner verification required.** Confirm project start date, reused work, contribution rights, team size and eligibility against rules. |
| Project license | ServiceImpact is licensed under MIT, Copyright (c) 2026 Yu Ding; see the root LICENSE. The Astronomy Shop source material retains Apache-2.0 terms. |
| Independent judge trial | Not performed; arrange a first-time user without advance instructions. |
| Devpost submission | Submission status has not been independently verified; the owner must confirm it. |

The updated official scoring is Relate and connected context 30, functionality and completeness 25, usefulness 20, documentation and reproducibility 15, and creativity 10 points. The overview and official rules differ on some wording about pre-existing work; the official rules require a new project started during the contest and disclosure of reused earlier code or libraries. Do not rely on an older announcement's scoring. The official rules govern.

## One sentence

ServiceImpact helps an engineer investigate a potentially failing infrastructure resource by connecting its declared dependency paths to potentially affected services, owners and runbooks.

## 30-second pitch

During an incident, dependency information, service ownership and operating guidance are often scattered. ServiceImpact starts from a resource, finds potentially affected services through bounded dependency paths, and lets an investigator inspect each relationship's configuration evidence alongside ownership and runbooks. Relate stores the connected graph and evaluates the bounded Cypher traversal; application code reconstructs paths and matches a separate evidence file. The demo shows potential impact, not observed failure or proven causality.

## Submission description draft

ServiceImpact is a local incident-investigation prototype built on embedded Neo4j Relate. Select a resource and a hop limit to find services that may be impacted through declared dependencies. Follow a highlighted dependency path, inspect the pinned configuration evidence for each hop, and see recorded service ownership and runbooks. The included example is a curated projection of OpenTelemetry Astronomy Shop; it is not a live outage or a complete architecture. Its owners and two runbooks are explicitly simulated ServiceImpact demo material.

## Capability and provenance disclosure draft

- Relate: embedded `relate-db==1.6.0`, local persistent store, parameterized Cypher relationship traversal and related context queries.
- Project code: Backstage snapshot validation/import, simple-path reconstruction, evidence matching and local Web/SVG UI.
- Third party: PyYAML 6.0.2 and a curated projection of OpenTelemetry Astronomy Shop configuration at the commit cited in the README and provenance manifest. Relate is Apache-2.0; PyYAML is MIT; upstream Astronomy Shop is Apache-2.0. Verify all applicable notices before submission.
- AI: AI coding assistance was used in this workspace for development, review, tests and documentation. **The owner must confirm all significant AI tools and actual contributions before using this as the official disclosure.** No LLM is required at runtime.
- No production owner, production runbook, observed incident, causal diagnosis, speed advantage or independent verification of database origin is asserted.

## Three technical points

1. **Bounded traversal.** Problem: identify services connected to an affected resource. Relate executes parameterized Cypher with an application-validated hop bound; application code reconstructs simple paths and avoids revisiting nodes. Verified against both scenarios and the cyclic graph test. The bound is 1–4; no large-graph benchmark is claimed.
2. **Dependency evidence.** Problem: a line alone does not explain why a relationship exists. Relate stores the relationship; application code matches a separately maintained provenance file against the curated catalog graph and displays a pinned source for each hop. Verified by dataset checks and inspector tests. The match does not prove database origin or live traffic.
3. **Investigation context.** Problem: an impact list is insufficient for action. Relate stores `OWNED_BY` and `HAS_RUNBOOK` links; the application combines their query results with impact paths in the UI. Both scenarios were checked in Chromium. Owners and runbooks are simulated, and only two runbooks exist.

## First-time judge review

The problem, graph direction and Relate/application division are documented in the README and demo script, but comprehension by an independent person has not been measured. Ask a person who has not worked on the project to use the README and app unaided; record where they hesitate before offering instructions. The connected workflow is the distinctive product idea; local HTTP, SVG, buttons and basic tests are supporting engineering rather than independent innovations. Avoid describing the prototype as a deployed incident platform or an autonomous agent.
