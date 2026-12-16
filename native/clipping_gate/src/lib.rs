use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

fn dot(a: &[f64], b: &[f64]) -> PyResult<f64> {
    if a.is_empty() || a.len() != b.len() {
        return Err(PyValueError::new_err("vectors must be non-empty and of equal length"));
    }
    Ok(a.iter().zip(b).map(|(x, y)| x * y).sum())
}

fn norm(a: &[f64]) -> PyResult<f64> {
    Ok(dot(a, a)?.sqrt())
}

/// Native equivalent of SovereignClippingGate.evaluate.
///
/// Returns (state_out, verdict, similarity_in, similarity_out,
/// angle_in_deg, dissipated_norm). Python retains receipt/reason formatting.
#[pyfunction]
fn evaluate_gate(
    state: Vec<f64>,
    anchor: Vec<f64>,
    threshold: f64,
) -> PyResult<(Vec<f64>, String, f64, f64, f64, f64)> {
    if !threshold.is_finite() || threshold <= 0.0 || threshold > 1.0 {
        return Err(PyValueError::new_err("threshold must lie in (0, 1]"));
    }
    let anchor_norm = norm(&anchor)?;
    if anchor_norm == 0.0 {
        return Err(PyValueError::new_err("cannot normalize the zero vector"));
    }
    let state_norm = norm(&state)?;
    let anchor_unit: Vec<f64> = anchor.iter().map(|v| v / anchor_norm).collect();
    let similarity = if state_norm == 0.0 {
        0.0
    } else {
        dot(&state, &anchor)? / (state_norm * anchor_norm)
    };
    let angle = similarity.clamp(-1.0, 1.0).acos().to_degrees();

    if similarity >= threshold {
        return Ok((state, "PASS".into(), similarity, similarity, angle, 0.0));
    }
    if state_norm == 0.0 {
        return Ok((state, "REJECT".into(), similarity, similarity, 180.0, 0.0));
    }
    if similarity <= 0.0 {
        return Ok((state, "REJECT".into(), similarity, similarity, angle, state_norm));
    }

    let state_unit: Vec<f64> = state.iter().map(|v| v / state_norm).collect();
    let parallel = dot(&state_unit, &anchor_unit)?;
    if parallel <= 0.0 {
        return Ok((state, "REJECT".into(), similarity, similarity, angle, state_norm));
    }
    let perpendicular: Vec<f64> = state_unit.iter()
        .zip(&anchor_unit)
        .map(|(s, a)| s - parallel * a)
        .collect();
    let perpendicular_norm = norm(&perpendicular)?;
    if perpendicular_norm == 0.0 {
        return Ok((state, "REJECT".into(), similarity, similarity, angle, state_norm));
    }

    let max_angle = threshold.acos();
    let sin_max = max_angle.sin();
    let clipped_unit: Vec<f64> = anchor_unit.iter()
        .zip(&perpendicular)
        .map(|(a, p)| threshold * a + sin_max * (p / perpendicular_norm))
        .collect();
    let clipped: Vec<f64> = clipped_unit.iter().map(|v| state_norm * v).collect();
    let removed: Vec<f64> = state.iter().zip(&clipped).map(|(s, c)| s - c).collect();
    let dissipated = norm(&removed)?;
    Ok((clipped, "CLIP".into(), similarity, threshold, angle, dissipated))
}

#[pymodule]
fn nova_conscientia_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(evaluate_gate, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn aligned_state_passes_unchanged() {
        let (out, verdict, sim, sim_out, angle, dissipated) =
            evaluate_gate(vec![2.0, 0.0], vec![1.0, 0.0], 0.9539).unwrap();
        assert_eq!(verdict, "PASS");
        assert_eq!(out, vec![2.0, 0.0]);
        assert!((sim - 1.0).abs() < 1e-14);
        assert_eq!(sim_out, sim);
        assert!(angle.abs() < 1e-7);
        assert_eq!(dissipated, 0.0);
    }

    #[test]
    fn outside_cone_is_projected_to_boundary() {
        let (out, verdict, _sim, sim_out, _angle, dissipated) =
            evaluate_gate(vec![0.9, 0.435889894], vec![1.0, 0.0], 0.9539).unwrap();
        assert_eq!(verdict, "CLIP");
        assert!((sim_out - 0.9539).abs() < 1e-14);
        let out_norm = norm(&out).unwrap();
        let cosine = out[0] / out_norm;
        assert!((cosine - 0.9539).abs() < 1e-12);
        assert!(dissipated > 0.0);
    }

    #[test]
    fn anti_aligned_state_is_rejected() {
        let (out, verdict, sim, sim_out, _angle, dissipated) =
            evaluate_gate(vec![-1.0, 0.0], vec![1.0, 0.0], 0.9539).unwrap();
        assert_eq!(verdict, "REJECT");
        assert_eq!(out, vec![-1.0, 0.0]);
        assert_eq!(sim, -1.0);
        assert_eq!(sim_out, sim);
        assert_eq!(dissipated, 1.0);
    }

    #[test]
    fn zero_and_mismatched_vectors_are_handled_fail_closed() {
        let zero = evaluate_gate(vec![0.0, 0.0], vec![1.0, 0.0], 0.9539).unwrap();
        assert_eq!(zero.1, "REJECT");
        assert!(evaluate_gate(vec![1.0], vec![1.0, 0.0], 0.9539).is_err());
        assert!(evaluate_gate(vec![1.0], vec![0.0], 0.0).is_err());
    }
}
