Seed only: refuse a false bound on machine arithmetic, as Stage 3 already does

`h i = g i` checks against `g: (i + 4 <= 9223372036854775807) => (i: I64) -> I64`,
though nothing constrains `i` and `i + 4` exceeds `I64` near its top. Stage 3 refuses it.
The seed states a bounded sort's range of every term of that sort, and machine arithmetic
keeps its carrier's sort, so the sum is held to `I64`'s range as a fact; in a precondition
the sum is exact, and the fact is false.

This branch states the range only of a term that is not arithmetic, and proves a guarded
step from its operand instead, so `i + 4 <= MAX` under `if i <= 100` is still accepted, as
Stage 3 accepts it. Both rules are in the first commit; the second adds ten cases and a test
file, `machine_arithmetic_range.rs`, that checks every bound proved over small signed and
unsigned ranges against both the exact and the wrapped result.

Checked on `e5cec2255`: `tooling/bootstrap.sh --seed-stage3 check`; the ten cases on the
seed and, through `tooling/run-stage-targets.sh --stage 3`, on Stage 3, with the same
answers; and the seed's `termination_regressions`, `linear_facts`, `range_facts`,
`grind_omega`, `tactic_omega` and `machine_clauses`, each with the same results as on
`e5cec2255` itself. Three of those fail one test each on `e5cec2255` without this branch:
`a_cps_call_drops_its_argument_fact`, `presburger_exchange_saturates_beyond_four_rounds`
and `omega_gcd_cuts_prove_parity_and_tightened_bounds`.

Two questions for review:

- Can any runtime operation other than an exact or a wrapping step reach this goal as a
  binary index term? The operand rule relies on there being none.
- Would you rather distinguish exact and machine arithmetic earlier, in elaboration, than
  keep this local rule? The rule is meant to be easy to remove when that happens.
