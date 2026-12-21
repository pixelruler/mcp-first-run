# Getting a useful release into maintainers' hands

**Status:** plan and draft copy, not a report of launches, integrations or adoption. Do not attribute use to another project without evidence and permission.

## Release note draft

> A server can start successfully and still break yesterday's caller. MCP First Run lets you check an install configuration, observe the tool list from one trusted local process, and compare its advertised inputs with a prior release. The included demo shows one safe change and one deliberate break. No key or hosted service is needed to try it. A passing report tells you exactly which checks ran; it does not certify a desktop client.

Suggested directory description: **Local release checks for MCP server maintainers: audit install snippets, observe stdio discovery, and flag advertised input changes in CI.**

Suggested demo (no external server or video required): run `mcp-first-run demo`; run `mcp-first-run demo --breaking`; point to the precise changed input in the report. Show the different exit statuses. End with a link to the example a maintainer can run from source. Do not cut away from a failed or inconclusive check.

## Release checklist

1. Run the hermetic test suite, then check a clean wheel install outside the source tree. Record the exact commit, interpreter and OS. Run the two demo commands and a bad configuration on the packaged CLI.
2. Review the license, documentation links and artifact contents; keep raw configs, logs and private planning files out. Verify repository-owner consent, project name availability, and release credentials before any public publication.
3. Publish a tagged source commit, changelog and reproducible installation instructions. Only mention a package index once that artifact is actually available. Keep marketing copy tied to the tested transport and protocol revisions.
4. Enable private security reports or publish a verified private contact before soliciting sensitive reports. Clearly mark external runtime/platform coverage that was not tested.
5. Offer a public, opt-in fixture format with synthetic identifiers. Never run a configuration someone pasted into an issue. Publish revised support coverage when evidence changes.

## First 90 days: experiments, not promises

| Window | Work | Evidence to collect | Stop or pivot |
| --- | --- | --- | --- |
| Days 1–30: observe real first runs | Recruit five willing maintainers through an opt-in call at release. Pair on their own installation docs. Measure time to first actionable report and collect one sanitized failure per distinct root cause. | A dated comparison against the maintainer's current workflow, a repro, a fix and an opt-in follow-up; ask whether they would keep the check in CI. | If it finds nothing new, isolate the most expensive repeated manual check before adding broad coverage. Do not manufacture integrations to hit the target. |
| Days 31–60: earn repeat runs | Help willing pilots land a minimal release check they actually want. Document fixed false positives. Prioritize one host or protocol revision repeatedly requested in real failures. | At least two independent maintainers choosing to run it on two releases is a useful experiment threshold. Link to integrations only with permission. | If a maintainer adopts but disables it, learn why. Prefer fewer, better findings over notifications. |
| Days 61–90: distribute the recipe | Write one evidence-backed migration case study with its owner's permission. Offer reusable installation snippets to interested SDK template owners. Publish a fixture matrix for tested revision/OS pairs. | Maintained integrations, repeated release runs, actionable issues caught, external fixture authors, triage time. Track regressions and unsupported cases alongside wins. | No mass PRs, cold outreach bursts, cloned projects or sponsor/endorsement claims. If direct users want a tiny fixture library rather than a new CLI, test that alternative. |

## Measurement without tracking users

Keep a dated ledger of published evidence. Distinguish a package download from an install, an install from a person, and an Actions invocation from a dependency graph entry. Record releases and real, distinct external repositories adopting the tool; distinguish examples, forks and self-owned repos. Label registry figures by source, dates and known automation. Report unique non-maintainer contributors with substantive merged changes separately from PR count. Do not introduce telemetry solely to generate these numbers.
