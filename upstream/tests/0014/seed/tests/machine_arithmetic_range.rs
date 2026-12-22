//! Certificate replay and negative controls for literal-step range goals.
use cinch::types::{check_linear_proof, linear_entails, ITerm, IdxCmp, IdxOp, IntSort, PTerm, Sorts};

fn le(a: ITerm, b: ITerm) -> PTerm {
    PTerm::Cmp(IdxCmp::Le, Box::new(a), Box::new(b))
}

#[test]
fn step_proof_cites_the_guard_and_rejects_a_weaker_guard() {
    let x = ITerm::Var("x".into());
    let sorts = Sorts { vars: vec![("x".into(), IntSort::Bounded(-128, 127))], ..Sorts::default() };
    let sum = ITerm::Bin(IdxOp::Add, Box::new(x.clone()), Box::new(ITerm::num(4)));
    let goal = le(sum.clone(), ITerm::num(127));
    let guard = |bound| le(x.clone(), ITerm::num(bound));
    let proof = linear_entails(&[guard(123)], &goal, &sorts).unwrap().remove(0);
    assert_eq!(proof.hyps_used(), vec![0]);
    assert!(check_linear_proof(&[guard(123)], &proof, &sorts));
    assert!(!check_linear_proof(&[guard(124)], &proof, &sorts));
    assert!(!check_linear_proof(&[], &proof, &sorts));
    // A wrapped result may be small even when the operand is large.
    assert!(linear_entails(&[le(sum, ITerm::num(0))], &guard(-4), &sorts).is_none());
}

#[test]
fn bounded_steps_require_the_correct_direction_and_a_single_operand() {
    let x = ITerm::Var("x".into());
    let sorts = Sorts { vars: vec![("x".into(), IntSort::Bounded(-128, 127))], ..Sorts::default() };
    let step = |op, a, n| ITerm::Bin(op, Box::new(a), Box::new(ITerm::num(n)));
    let guard = le(x.clone(), ITerm::num(100));
    for term in [
        step(IdxOp::Sub, x.clone(), 4),
        step(IdxOp::Mul, x.clone(), 4),
        step(IdxOp::Add, step(IdxOp::Add, x.clone(), 1), 3),
    ] {
        let goal = le(term, ITerm::num(100));
        assert!(linear_entails(std::slice::from_ref(&guard), &goal, &sorts).is_none());
    }
}

#[test]
fn every_proved_small_step_holds_for_both_exact_and_wrapping_arithmetic() {
    let x = ITerm::Var("x".into());
    for (lo, hi) in [(-4, 3), (0, 7)] {
        let sorts = Sorts { vars: vec![("x".into(), IntSort::Bounded(lo, hi))], ..Sorts::default() };
        for op in [IdxOp::Add, IdxOp::Sub] {
            for k in lo..=hi {
                let term = ITerm::Bin(op, Box::new(x.clone()), Box::new(ITerm::num(k)));
                for value in lo..=hi {
                    let facts = [le(ITerm::num(value), x.clone()), le(x.clone(), ITerm::num(value))];
                    let exact = if op == IdxOp::Add { value + k } else { value - k };
                    let wrapped = lo + (exact - lo).rem_euclid(hi - lo + 1);
                    for b in lo..=hi {
                        let upper = le(term.clone(), ITerm::num(b));
                        let lower = le(ITerm::num(b), term.clone());
                        if linear_entails(&facts, &upper, &sorts).is_some() {
                            assert!(exact <= b && wrapped <= b, "{value} {op:?} {k} <= {b}");
                        }
                        if linear_entails(&facts, &lower, &sorts).is_some() {
                            assert!(b <= exact && b <= wrapped, "{b} <= {value} {op:?} {k}");
                        }
                    }
                }
            }
        }
    }
}
