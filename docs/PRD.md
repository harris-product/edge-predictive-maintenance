# PRD: Edge predictive maintenance

**Owner:** Harris · **Status:** MVP on simulated data

## Problem

Most motors, pumps and fans in a plant have no condition monitoring. Route-based vibration surveys happen monthly at best, and online systems are priced for critical assets only. So the long tail of "important but not critical" machines fails without warning, and those failures cost downtime, overtime and secondary damage.

## Users

- **Maintenance lead:** wants early warning on many assets without a specialist on each.
- **Reliability engineer:** wants trustworthy features and a clear basis for each alarm, not a black box.
- **Site / OT manager:** wants something cheap, local and easy to approve on the network.

## Goals

1. Detect a sustained change in vibration on any rotating machine with no labelled fault data.
2. Run entirely on a sub-£15 device; send only features and alarms, not raw data.
3. Give a first hint at the cause, and say plainly that it's a hint.
4. Near-zero false alarms, because alarm fatigue kills these projects.

## Non-goals

- Replacing a vibration analyst's diagnosis.
- Remaining-useful-life prediction (needs run-to-failure data).
- Safety-rated protection. This is monitoring, not a trip.

## Success measures (for a pilot on 10 machines)

| Measure | Target |
|---|---|
| False alarms per machine per month | < 1 |
| Faults found by route surveys that the device flagged first | ≥ 80% |
| Install time per machine | < 30 minutes |
| Hardware cost per machine | < £15 |

## Risks

| Risk | Mitigation |
|---|---|
| Baseline learned while the machine was already faulty | Relearn after maintenance (BOOT button); compare against sister machines later |
| Variable-speed machines shift every band | Next: track running speed and use order-normalised bands |
| 1 kHz sampling misses very high-frequency bearing signatures | Fine for early-stage detection via kurtosis; a faster sensor (ADXL355) is the upgrade path |
| MPU6050 mounting changes readings | Standard mounting guide; relearn after any re-mount |

## Milestones

1. ✅ Features, robust detector, fault simulator, tests; C++/Python parity in CI
2. ⏳ First flash and bench test on a desk fan with a deliberate imbalance (blu-tack on a blade)
3. ⏳ Running-speed tracking for variable-speed machines
4. ⏳ Fleet view: many sensors, one dashboard, MCP tools so an agent can answer "which machines need attention?"
5. ⏳ Pilot on a real site
