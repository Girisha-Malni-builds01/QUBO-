"""Streamlit dashboard for Hybrid QUBO 3D Container Loading & Experimental PQC."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List

import pandas as pd
import streamlit as st

from config import (
    DEFAULT_CONTAINER_HEIGHT,
    DEFAULT_CONTAINER_LENGTH,
    DEFAULT_CONTAINER_WIDTH,
    DEFAULT_MAX_PAYLOAD_KG,
    DEFAULT_MAX_TOTAL_CANDIDATES,
    DEFAULT_NUM_READS,
    DEFAULT_SEED,
)
from engine.classical_optimizer import run_classical_ffd
from engine.geometry import DEFAULT_PALETTE, load_packages_from_csv
from engine.qubo_optimizer import run_qubo_hybrid
from models.container import ContainerSpec, OptimizationResult, PackageSpec
from security.pqc import check_pqc_availability, run_pqc_workflow
from visualisation.container_3d import build_container_3d_figure

SAMPLE_CSV_PATH = Path(__file__).parent / "data" / "sample_packages.csv"

st.set_page_config(
    page_title="Hybrid QUBO 3D Container Optimizer",
    page_icon="📦",
    layout="wide",
)


def _init_session_state() -> None:
    if "packages" not in st.session_state:
        st.session_state.packages = load_packages_from_csv(SAMPLE_CSV_PATH)
    if "classical_result" not in st.session_state:
        st.session_state.classical_result = None
    if "qubo_result" not in st.session_state:
        st.session_state.qubo_result = None
    if "pqc_report" not in st.session_state:
        st.session_state.pqc_report = None


def _run_both_optimisers(
    container: ContainerSpec,
    packages: List[PackageSpec],
    seed: int,
    num_reads: int,
    max_candidates: int,
    use_cloud: bool,
) -> None:
    st.session_state.classical_result = run_classical_ffd(container, packages)
    st.session_state.qubo_result = run_qubo_hybrid(
        container=container,
        packages=packages,
        seed=seed,
        num_reads=num_reads,
        max_total_candidates=max_candidates,
        use_cloud=use_cloud,
    )
    st.session_state.pqc_report = None


def _build_package_table(
    packages: List[PackageSpec],
    result: OptimizationResult | None,
) -> pd.DataFrame:
    loaded_counts: Dict[str, int] = {}
    if result is not None:
        for p in result.placements:
            loaded_counts[p.package_id] = loaded_counts.get(p.package_id, 0) + 1

    rows = []
    for pkg in packages:
        loaded_qty = loaded_counts.get(pkg.package_id, 0) if result is not None else 0
        unloaded_qty = (pkg.quantity - loaded_qty) if result is not None else pkg.quantity
        rows.append(
            {
                "Product ID": pkg.package_id,
                "Quantity": pkg.quantity,
                "Loaded": loaded_qty if result is not None else "—",
                "Unloaded": unloaded_qty if result is not None else "—",
                "Dimensions (L×W×H m)": f"{pkg.length:.2f} × {pkg.width:.2f} × {pkg.height:.2f}",
                "Unit Volume (m³)": round(pkg.volume, 3),
                "Unit Weight (kg)": round(pkg.weight, 1),
                "Rotation": "Yes" if pkg.allow_rotation else "No",
                "Colour": pkg.color,
            }
        )
    return pd.DataFrame(rows)


def _export_payload(
    classical: OptimizationResult | None,
    qubo: OptimizationResult | None,
) -> str:
    payload: Dict[str, object] = {}
    if classical is not None:
        payload["classical_ffd"] = {
            "metrics": asdict(classical.metrics),
            "placements": [asdict(p) for p in classical.placements],
        }
    if qubo is not None:
        payload["hybrid_qubo"] = {
            "metrics": asdict(qubo.metrics),
            "placements": [asdict(p) for p in qubo.placements],
        }
    return json.dumps(payload, indent=2)


def main() -> None:
    _init_session_state()

    # Top Header
    st.title("Hybrid QUBO-Based 3D Container Loading Optimisation")
    st.caption(
        "Research prototype comparing deterministic Classical First-Fit Decreasing (FFD) "
        "against a Hybrid QUBO workflow (D-Wave Ocean SDK / Simulated Annealing + Classical Repair), "
        "with an independent experimental Post-Quantum Cryptography (liboqs) verification module."
    )

    # Top Control Bar: Container Configuration & Data I/O
    with st.container(border=True):
        col_dim, col_io = st.columns([1.3, 1.0], gap="large")

        with col_dim:
            st.subheader("Container Configuration", anchor=False)
            c1, c2, c3, c4 = st.columns(4)
            length = c1.number_input("Length (m)", min_value=0.5, max_value=20.0, value=DEFAULT_CONTAINER_LENGTH, step=0.1)
            width = c2.number_input("Width (m)", min_value=0.5, max_value=10.0, value=DEFAULT_CONTAINER_WIDTH, step=0.05)
            height = c3.number_input("Height (m)", min_value=0.5, max_value=10.0, value=DEFAULT_CONTAINER_HEIGHT, step=0.05)
            max_weight = c4.number_input("Max Payload (kg)", min_value=100.0, max_value=100000.0, value=DEFAULT_MAX_PAYLOAD_KG, step=500.0)
            container = ContainerSpec(length=length, width=width, height=height, max_weight=max_weight)

        with col_io:
            st.subheader("Dataset & Export", anchor=False)
            b1, b2, b3 = st.columns(3)
            if b1.button("Load Sample Dataset", use_container_width=True):
                st.session_state.packages = load_packages_from_csv(SAMPLE_CSV_PATH)
                st.session_state.classical_result = None
                st.session_state.qubo_result = None
                st.rerun()

            uploaded_csv = b2.file_uploader("Import CSV", type=["csv"], label_visibility="collapsed")
            if uploaded_csv is not None:
                try:
                    st.session_state.packages = load_packages_from_csv(uploaded_csv)
                    st.session_state.classical_result = None
                    st.session_state.qubo_result = None
                    st.success(f"Loaded {len(st.session_state.packages)} package types from CSV.")
                except Exception as exc:
                    st.error(f"CSV error: {exc}")

            export_json = _export_payload(st.session_state.classical_result, st.session_state.qubo_result)
            b3.download_button(
                "Export Results",
                data=export_json,
                file_name="container_loading_results.json",
                mime="application/json",
                disabled=(st.session_state.classical_result is None and st.session_state.qubo_result is None),
                use_container_width=True,
            )

    # Sidebar: Solver Controls & Manual Package Entry
    with st.sidebar:
        st.header("Optimisation Controls")
        seed = st.number_input("Random Seed (QUBO)", min_value=0, max_value=999999, value=DEFAULT_SEED, step=1)
        num_reads = st.slider("Simulated Annealing Reads", min_value=50, max_value=1000, value=DEFAULT_NUM_READS, step=50)
        max_candidates = st.slider("Max QUBO Candidates", min_value=40, max_value=300, value=DEFAULT_MAX_TOTAL_CANDIDATES, step=20)
        use_cloud = st.checkbox("Try D-Wave Leap QPU (if configured)", value=False)

        if st.button("Run Classical & Hybrid QUBO", type="primary", use_container_width=True):
            _run_both_optimisers(
                container=container,
                packages=st.session_state.packages,
                seed=int(seed),
                num_reads=int(num_reads),
                max_candidates=int(max_candidates),
                use_cloud=use_cloud,
            )

        st.divider()
        with st.expander("Add Package Manually"):
            with st.form("manual_pkg_form", clear_on_submit=True):
                pid = st.text_input("Package ID", value=f"CUSTOM-{len(st.session_state.packages) + 1}")
                pl = st.number_input("Length (m)", min_value=0.1, max_value=15.0, value=1.0, step=0.1)
                pw = st.number_input("Width (m)", min_value=0.1, max_value=10.0, value=0.8, step=0.1)
                ph = st.number_input("Height (m)", min_value=0.1, max_value=10.0, value=0.8, step=0.1)
                pwt = st.number_input("Weight (kg)", min_value=1.0, max_value=20000.0, value=150.0, step=10.0)
                pqty = st.number_input("Quantity", min_value=1, max_value=50, value=1, step=1)
                prot = st.checkbox("Allow Rotation", value=True)
                pcol = st.color_picker("Colour", value=DEFAULT_PALETTE[len(st.session_state.packages) % len(DEFAULT_PALETTE)])
                if st.form_submit_button("Add Package", use_container_width=True):
                    try:
                        st.session_state.packages.append(
                            PackageSpec(
                                package_id=pid.strip(),
                                length=float(pl),
                                width=float(pw),
                                height=float(ph),
                                weight=float(pwt),
                                quantity=int(pqty),
                                allow_rotation=prot,
                                color=pcol,
                            )
                        )
                        st.session_state.classical_result = None
                        st.session_state.qubo_result = None
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))

    # Auto-run on initial load so the dashboard is immediately demonstrable
    if st.session_state.classical_result is None or st.session_state.qubo_result is None:
        _run_both_optimisers(
            container=container,
            packages=st.session_state.packages,
            seed=int(seed),
            num_reads=int(num_reads),
            max_candidates=int(max_candidates),
            use_cloud=use_cloud,
        )

    classical_res: OptimizationResult = st.session_state.classical_result
    qubo_res: OptimizationResult = st.session_state.qubo_result

    # Interactive Algorithm Selector
    st.subheader("3D Loading Visualisation & Metrics", anchor=False)
    algo_choice = st.radio(
        "Select 3D Arrangement View",
        options=["Hybrid QUBO", "Classical FFD"],
        horizontal=True,
    )
    active_res = qubo_res if algo_choice == "Hybrid QUBO" else classical_res

    vis_col, metrics_col = st.columns([2.2, 1.0], gap="large")

    with vis_col:
        fig = build_container_3d_figure(
            container=container,
            placements=active_res.placements,
            title=f"{active_res.metrics.algorithm_name} — {active_res.metrics.volume_utilization_pct:.1f}% Volume Utilisation",
        )
        st.plotly_chart(fig, use_container_width=True)

    with metrics_col:
        m = active_res.metrics
        st.markdown(f"### {m.algorithm_name} Metrics")
        st.write(f"**Container:** {container.length:.2f} × {container.width:.2f} × {container.height:.2f} m ({container.volume:.2f} m³)")
        r1c1, r1c2 = st.columns(2)
        r1c1.metric("Total Packages", m.total_items)
        r1c2.metric("Loaded / Unloaded", f"{m.loaded_count} / {m.unloaded_count}")

        r2c1, r2c2 = st.columns(2)
        r2c1.metric("Loaded Volume", f"{m.loaded_volume:.2f} m³")
        r2c2.metric("Volume Utilisation", f"{m.volume_utilization_pct:.1f}%")

        r3c1, r3c2 = st.columns(2)
        r3c1.metric("Loaded Weight", f"{m.loaded_weight:.0f} kg")
        r3c2.metric("Weight Utilisation", f"{m.weight_utilization_pct:.1f}%")

        r4c1, r4c2 = st.columns(2)
        r4c1.metric("Runtime", f"{m.runtime_seconds:.3f} s")
        r4c2.metric("Feasibility", "VALID" if m.is_feasible else "INVALID")

        st.caption(f"Solver: {m.solver_info}")
        if m.qubo_energy is not None:
            st.caption(f"QUBO Energy: {m.qubo_energy:.3f} | Variables: {m.num_variables} | Seed: {m.seed}")

        if active_res.unloaded_items:
            with st.expander(f"Unloaded Items ({len(active_res.unloaded_items)})"):
                for it in active_res.unloaded_items:
                    st.write(f"- `{it.item_id}` ({it.length:.2f}×{it.width:.2f}×{it.height:.2f} m, {it.weight:.0f} kg)")

    # Side-by-Side Algorithm Comparison
    st.subheader("Classical vs Hybrid QUBO Comparison", anchor=False)
    comp_df = pd.DataFrame(
        [
            {
                "Metric": "Volume Utilisation (%)",
                "Classical FFD": f"{classical_res.metrics.volume_utilization_pct:.2f}%",
                "Hybrid QUBO": f"{qubo_res.metrics.volume_utilization_pct:.2f}%",
            },
            {
                "Metric": "Packages Packed",
                "Classical FFD": f"{classical_res.metrics.loaded_count} / {classical_res.metrics.total_items}",
                "Hybrid QUBO": f"{qubo_res.metrics.loaded_count} / {qubo_res.metrics.total_items}",
            },
            {
                "Metric": "Total Loaded Volume (m³)",
                "Classical FFD": f"{classical_res.metrics.loaded_volume:.3f}",
                "Hybrid QUBO": f"{qubo_res.metrics.loaded_volume:.3f}",
            },
            {
                "Metric": "Runtime (s)",
                "Classical FFD": f"{classical_res.metrics.runtime_seconds:.4f}",
                "Hybrid QUBO": f"{qubo_res.metrics.runtime_seconds:.4f}",
            },
            {
                "Metric": "Constraint Violations (Boundary / Overlap / Weight)",
                "Classical FFD": f"{classical_res.metrics.boundary_violations} / {classical_res.metrics.overlap_violations} / {classical_res.metrics.weight_violation}",
                "Hybrid QUBO": f"{qubo_res.metrics.boundary_violations} / {qubo_res.metrics.overlap_violations} / {qubo_res.metrics.weight_violation}",
            },
            {
                "Metric": "QUBO Energy",
                "Classical FFD": "N/A",
                "Hybrid QUBO": f"{qubo_res.metrics.qubo_energy:.4f}" if qubo_res.metrics.qubo_energy is not None else "N/A",
            },
            {
                "Metric": "Solver Info",
                "Classical FFD": classical_res.metrics.solver_info,
                "Hybrid QUBO": qubo_res.metrics.solver_info,
            },
        ]
    )
    st.dataframe(comp_df, use_container_width=True, hide_index=True)

    # Package Inventory Table
    st.subheader(f"Package Manifest ({active_res.metrics.algorithm_name})", anchor=False)
    pkg_df = _build_package_table(st.session_state.packages, active_res)
    st.dataframe(pkg_df, use_container_width=True, hide_index=True)

    # Separate Experimental PQC Module
    st.divider()
    st.subheader("Experimental Post-Quantum Cryptographic Protection (liboqs)", anchor=False)
    st.info(
        "Architectural separation notice: QUBO optimisation and simulated annealing are NOT post-quantum cryptography. "
        "This separate experimental module demonstrates NIST-standardised PQC primitives (ML-KEM-768, AES-256-GCM, ML-DSA-65) "
        "to protect exported optimisation metadata and detect payload tampering."
    )

    pqc_avail = check_pqc_availability()
    if pqc_avail.available:
        st.success(pqc_avail.message)
    else:
        st.warning(f"{pqc_avail.message} Optimisation features remain fully operational.")

    if st.button("Run PQC Key Exchange, Encryption & Signature Verification"):
        sample_payload = {
            "algorithm": active_res.metrics.algorithm_name,
            "container_m": [container.length, container.width, container.height],
            "loaded_count": active_res.metrics.loaded_count,
            "loaded_volume": round(active_res.metrics.loaded_volume, 4),
            "volume_utilization_pct": round(active_res.metrics.volume_utilization_pct, 2),
            "is_feasible": active_res.metrics.is_feasible,
        }
        st.session_state.pqc_report = run_pqc_workflow(sample_payload)

    if st.session_state.pqc_report is not None:
        rep = st.session_state.pqc_report
        if rep.available:
            p1, p2, p3 = st.columns(3)
            with p1:
                st.markdown("**1. Key Establishment (ML-KEM-768)**")
                st.write(f"Public Key: {rep.kem_public_key_bytes} B")
                st.write(f"Ciphertext: {rep.kem_ciphertext_bytes} B")
                st.write(f"Shared Secret Match: `{rep.shared_secrets_match}` ({rep.shared_secret_bytes} B)")
            with p2:
                st.markdown("**2. Authenticated Encryption**")
                st.write(f"Cipher: `{rep.aead_algorithm}`")
                st.write(f"Encrypted Payload: {rep.encrypted_payload_bytes} B")
                st.write(f"Decryption Verified: `{rep.decryption_verified}`")
            with p3:
                st.markdown("**3. Digital Signature (ML-DSA-65)**")
                st.write(f"Public Key / Sig: {rep.sig_public_key_bytes} B / {rep.signature_bytes} B")
                st.write(f"Original Valid: `{rep.signature_valid_original}`")
                st.write(f"Tampered Valid: `{rep.signature_valid_tampered}` (Detected: `{rep.tamper_detected}`)")
        else:
            st.warning(rep.status_message)


if __name__ == "__main__":
    main()
