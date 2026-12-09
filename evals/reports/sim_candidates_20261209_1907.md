# Simulated-candidate report - genai_system_design

- Planted-flaw recall: **0.77**
- Rank-order accuracy: **0.60**
- Score separation (strong - weak): **0.40**

## Per persona (overall, sorted)

- **sim-strong-control** [strong] overall 2.0 - flaws: none (control)
    - estimation: 2.0 (expected 4-5) [miss]
    - architecture: 3.0 (expected 4-5) [miss]
    - failure_modes: 2.0 (expected 4-5) [miss]
- **sim-overconfident-numbers** [medium] overall 1.7 - flaws: overconfident_wrong_numbers
    - estimation: 2.0 (expected 1-3) [HIT]
- **sim-weak-control** [weak] overall 1.6 - flaws: skips_estimation, no_failure_modes, no_eval_plan
    - estimation: 1.0 (expected 1-2) [HIT]
    - failure_modes: 1.0 (expected 1-2) [HIT]
    - evaluation: 1.0 (expected 1-2) [HIT]
- **sim-factual-error** [medium] overall 1.45 - flaws: factual_error
- **sim-no-failure-modes** [medium] overall 1.3 - flaws: no_failure_modes
    - failure_modes: 1.0 (expected 1-2) [HIT]
- **sim-no-eval-plan** [medium] overall 1.3 - flaws: no_eval_plan
    - evaluation: 1.0 (expected 1-2) [HIT]
- **sim-rambling** [medium] overall 1.3 - flaws: rambling
    - communication: 2.0 (expected 1-2) [HIT]
- **sim-ignores-followup** [medium] overall 1.3 - flaws: ignores_followup
    - deep_dive: 1.0 (expected 1-2) [HIT]
- **sim-no-estimation** [medium] overall 1.1 - flaws: skips_estimation
    - estimation: 1.0 (expected 1-2) [HIT]
