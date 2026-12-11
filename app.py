"""CargoOpt3D: Enterprise 3D Container Load Planner & PQC Secure Manifest System."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pandas as pd
import plotly.express as px
import streamlit as st

from src.classical.ffd import first_fit_decreasing
from src.evaluation.experiments import (
    SCENARIO_SPECS,
    generate_experiment_insights,
    load_packages_csv,
    load_scenario,
    persist_experiment_bundle,
    run_dataset_experiment,
    select_3d_arrangements,
    summarize_experiments,
)
from src.feasibility import validate_packing
from src.hybrid.solver import detect_solver_backend, run_hybrid
from src.io_utils import load_packages, packages_from_upload
from src.models import Container, Package, Placement
from src.visualisation.container_3d import CAMERA_PRESETS, package_color_map, packing_figure
from pqc.client import run_client_session
from pqc.kem import generate_keypair as kem_keygen
from pqc.manifest import canonical_json_bytes, create_manifest
from pqc.server import running_server
from pqc.signatures import generate_keypair as sig_keygen

ROOT = Path(__file__).parent

CONTAINER_PRESETS = {
    "20' Dry Cargo": {"id": "C20-DRY", "length": 5900, "width": 2350, "height": 2390, "weight": 22000.0},
    "40' Dry Cargo": {"id": "C40-DRY", "length": 12030, "width": 2350, "height": 2390, "weight": 26500.0},
    "Custom Container": {"id": "C-CUSTOM", "length": 5900, "width": 2350, "height": 2390, "weight": 22000.0},
}

st.set_page_config(
    page_title="CargoOpt3D | Container Load & PQC Manifest",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
<style>
  :root {
    --teal: #0d9488;
    --teal-dark: #0f766e;
    --border: #e2e8f0;
    --header-bg: #f1f5f9;
    --surface: #ffffff;
    --muted: #64748b;
    --ink: #0f172a;
  }
  .stApp {
    background-color: #f8fafc;
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
  }
  .block-container {
    padding-top: 1.1rem !important;
    padding-bottom: 1.5rem !important;
    max-width: 1440px;
  }
  /* Header bar */
  .co-topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.45rem 0 0.75rem 0;
    border-bottom: 1px solid var(--border);
    margin-bottom: 0.75rem;
  }
  .co-brand {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .co-badge {
    width: 28px;
    height: 22px;
    border-radius: 4px;
    background: linear-gradient(135deg, #14b8a6 0%, #0d9488 100%);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: white;
    font-weight: 700;
    font-size: 13px;
    box-shadow: 0 1px 2px rgba(13, 148, 136, 0.25);
  }
  .co-title {
    font-size: 1.25rem;
    font-weight: 700;
    color: var(--ink);
    letter-spacing: -0.01em;
  }
  .co-subtitle {
    font-size: 0.78rem;
    color: var(--muted);
    background: #e2e8f0;
    padding: 2px 8px;
    border-radius: 999px;
    font-weight: 500;
  }
  /* Clean enterprise tables */
  .co-table-wrap {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 6px;
    overflow-x: auto;
    margin-bottom: 0.85rem;
  }
  table.co-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.83rem;
  }
  table.co-table th {
    background: var(--header-bg);
    color: #334155;
    font-weight: 600;
    text-align: left;
    padding: 7px 12px;
    border-bottom: 1px solid var(--border);
    border-right: 1px solid #e9eef5;
    white-space: nowrap;
  }
  table.co-table th.num, table.co-table td.num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  table.co-table td {
    padding: 7px 12px;
    border-bottom: 1px solid #f1f5f9;
    border-right: 1px solid #f1f5f9;
    color: #1e293b;
  }
  table.co-table tr:last-child td {
    border-bottom: none;
  }
  .color-swatch {
    display: inline-block;
    width: 44px;
    height: 16px;
    border-radius: 2px;
    border: 1px solid rgba(15, 23, 42, 0.22);
    vertical-align: middle;
  }
  /* Loads boxed key-value form */
  .co-kv-row {
    display: grid;
    grid-template-columns: 1.15fr 1.85fr;
    gap: 8px;
    align-items: center;
    margin-bottom: 7px;
  }
  .co-kv-label {
    font-size: 0.82rem;
    color: #475569;
    font-weight: 500;
  }
  .co-kv-boxes {
    display: flex;
    gap: 6px;
  }
  .co-kv-box {
    flex: 1;
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 5px 9px;
    font-size: 0.82rem;
    color: #0f172a;
    font-variant-numeric: tabular-nums;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .co-kv-unit {
    color: #64748b;
    font-size: 0.76rem;
    margin-left: 4px;
  }
  .co-card {
    background: #ffffff;
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 0.85rem 1rem;
  }
  .co-footer-bar {
    background: #f8fafc;
    border-top: 1px solid var(--border);
    padding: 7px 12px;
    font-size: 0.8rem;
    color: #475569;
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    justify-content: flex-end;
    border-radius: 0 0 6px 6px;
  }
  .co-pill-pass {
    background: #dcfce7;
    color: #166534;
    padding: 1px 8px;
    border-radius: 999px;
    font-weight: 600;
    font-size: 0.75rem;
  }
  .co-pill-fail {
    background: #fee2e2;
    color: #991b1b;
    padding: 1px 8px;
    border-radius: 999px;
    font-weight: 600;
    font-size: 0.75rem;
  }
  /* Style primary buttons teal */
  button[kind="primary"], div.stButton > button[kind="primary"] {
    background-color: #0d9488 !important;
    border-color: #0d9488 !important;
    color: #ffffff !important;
  }
  button[kind="primary"]:hover, div.stButton > button[kind="primary"]:hover {
    background-color: #0f766e !important;
    border-color: #0f766e !important;
  }
  .stTabs [data-baseweb="tab-list"] {
    gap: 4px;
    border-bottom: 1px solid var(--border);
  }
  .stTabs [aria-selected="true"] {
    color: #0d9488 !important;
    border-bottom-color: #0d9488 !important;
    font-weight: 600;
  }
</style>
""",
    unsafe_allow_html=True,
)


def _ensure_session_defaults():
    if "show_importer" not in st.session_state:
        st.session_state["show_importer"] = False
    if "container_preset" not in st.session_state:
        st.session_state["container_preset"] = "20' Dry Cargo"
    if "seed" not in st.session_state:
        st.session_state["seed"] = 42
    if "reads" not in st.session_state:
        st.session_state["reads"] = 50
    if "max_candidates" not in st.session_state:
        st.session_state["max_candidates"] = 8
    if "active_method" not in st.session_state:
        st.session_state["active_method"] = "classical"
    if "builtin_dataset" not in st.session_state:
        st.session_state["builtin_dataset"] = "final_demo_15"


_ensure_session_defaults()

# Load packages (built-in dataset or uploaded/edited)
BUILTIN_DATASETS = {
    "final_demo_15": ("Final Demo (15 pkgs, incl. rejection)", ROOT / "data" / "final_demo_15.csv"),
    "sample_12": ("Sample Dataset (12 pkgs)", ROOT / "data" / "sample_packages.json"),
    "small_10": ("Small Scenario (10 pkgs)", ROOT / "data" / "scenario_small_10.csv"),
    "medium_15": ("Medium Scenario (15 pkgs)", ROOT / "data" / "scenario_medium_15.csv"),
    "large_20": ("Larger Scenario (20 pkgs)", ROOT / "data" / "scenario_large_20.csv"),
}

if "uploaded_packages" in st.session_state and st.session_state["uploaded_packages"] is not None:
    packages = st.session_state["uploaded_packages"]
    dataset_label = st.session_state.get("uploaded_name", "Custom / Edited dataset")
else:
    ds_label, ds_path = BUILTIN_DATASETS[st.session_state["builtin_dataset"]]
    packages = load_packages(ds_path) if ds_path.suffix == ".json" else load_packages_csv(ds_path)
    dataset_label = ds_label

color_map = package_color_map(packages)
backend_status = detect_solver_backend("simulated_annealing")

# Top Header Bar
h_left, h_mid, h_btn1, h_btn2 = st.columns([3.0, 2.4, 1.3, 1.3])
with h_left:
    st.markdown(
        '<div class="co-brand">'
        '<span class="co-badge">▦</span>'
        '<span class="co-title">Container load</span>'
        '<span class="co-subtitle">CargoOpt3D + PQC</span>'
        '</div>',
        unsafe_allow_html=True,
    )
with h_mid:
    st.caption(
        f"Dataset: **{dataset_label}** | "
        f"Solver: `{backend_status['solver_backend']}`"
    )

# Determine current container from session state
preset_name = st.session_state["container_preset"]
preset_cfg = CONTAINER_PRESETS[preset_name]
c_len = int(st.session_state.get("custom_len", preset_cfg["length"])) if preset_name == "Custom Container" else preset_cfg["length"]
c_wid = int(st.session_state.get("custom_wid", preset_cfg["width"])) if preset_name == "Custom Container" else preset_cfg["width"]
c_hgt = int(st.session_state.get("custom_hgt", preset_cfg["height"])) if preset_name == "Custom Container" else preset_cfg["height"]
c_wgt = float(st.session_state.get("custom_wgt", preset_cfg["weight"])) if preset_name == "Custom Container" else preset_cfg["weight"]
container = Container(preset_cfg["id"], c_len, c_wid, c_hgt, c_wgt)

# Auto-run Classical FFD once on initial load so the 3D view & tables are populated immediately
if "classical" not in st.session_state or st.session_state.get("last_container_sig") != (container, tuple(packages)):
    t0 = time.perf_counter()
    pl, unplaced = first_fit_decreasing(container, packages)
    elapsed = time.perf_counter() - t0
    st.session_state["classical"] = {
        "placements": pl,
        "unplaced": unplaced,
        "runtime": elapsed,
        "label": "Classical FFD",
    }
    st.session_state.pop("hybrid", None)
    st.session_state["active_method"] = "classical"
    st.session_state["last_container_sig"] = (container, tuple(packages))

active_key = st.session_state["active_method"]
if active_key not in st.session_state:
    active_key = "classical"
active_item = st.session_state[active_key]
active_placements = active_item["placements"]
active_metrics = validate_packing(container, packages, active_placements)
placed_ids = {p.package_id for p in active_placements}

active_manifest = create_manifest(
    container.__dict__,
    [p.__dict__ for p in active_placements],
    {
        "method": active_item["label"],
        "feasible": active_metrics["feasible"],
        "utilisation_percent": round(active_metrics["utilisation_percent"], 4),
    },
)

with h_btn1:
    st.download_button(
        "Export guideline",
        data=json.dumps(active_manifest, indent=2),
        file_name=f"{active_key}_manifest.json",
        mime="application/json",
        use_container_width=True,
    )
with h_btn2:
    if st.button("Import product", type="primary", use_container_width=True):
        st.session_state["show_importer"] = not st.session_state["show_importer"]

if st.session_state["show_importer"]:
    with st.container(border=True):
        imp_c0, imp_c1, imp_c2 = st.columns([1.6, 2.4, 1.0])
        with imp_c0:
            ds_key = st.selectbox(
                "Built-in dataset",
                list(BUILTIN_DATASETS.keys()),
                index=list(BUILTIN_DATASETS.keys()).index(st.session_state["builtin_dataset"]),
                format_func=lambda k: BUILTIN_DATASETS[k][0],
            )
            if ds_key != st.session_state["builtin_dataset"]:
                st.session_state["builtin_dataset"] = ds_key
                st.session_state["uploaded_packages"] = None
                st.session_state["show_importer"] = False
                st.rerun()
        with imp_c1:
            uploaded = st.file_uploader("Upload package list (CSV or JSON)", type=["csv", "json"])
            if uploaded is not None:
                try:
                    loaded = packages_from_upload(uploaded)
                    st.session_state["uploaded_packages"] = loaded
                    st.session_state["uploaded_name"] = f"{uploaded.name} ({len(loaded)} packages)"
                    st.session_state["show_importer"] = False
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not parse file: {exc}")
        with imp_c2:
            if st.button("Reset to Default Demo", use_container_width=True):
                st.session_state["uploaded_packages"] = None
                st.session_state["builtin_dataset"] = "final_demo_15"
                st.session_state["show_importer"] = False
                st.rerun()

# Top-level Navigation Tabs
main_tab, exp_tab, pqc_tab, bench_tab = st.tabs([
    "Container Load",
    "Experimental Benchmarking",
    "PQC Client-Server Demo (ML-KEM & ML-DSA)",
    "Performance Study & Research Report",
])

# ==============================================================================
# TAB 1: CONTAINER LOAD (MATCHES REFERENCE SCREENSHOT STYLE)
# ==============================================================================
with main_tab:
    # 1. Container Strip Table
    csel_col, cinfo_col = st.columns([1.4, 3.6])
    with csel_col:
        chosen_preset = st.selectbox(
            "Container type",
            list(CONTAINER_PRESETS.keys()),
            index=list(CONTAINER_PRESETS.keys()).index(st.session_state["container_preset"]),
            label_visibility="collapsed",
        )
        if chosen_preset != st.session_state["container_preset"]:
            st.session_state["container_preset"] = chosen_preset
            st.rerun()
    with cinfo_col:
        st.markdown(
            f"""
            <div class="co-table-wrap" style="margin-bottom:0.5rem;">
              <table class="co-table">
                <thead>
                  <tr>
                    <th>SCAC / ID</th>
                    <th class="num">Seq.</th>
                    <th class="num">Qty</th>
                    <th class="num">Used</th>
                    <th>Dimensions (L × W × H mm)</th>
                    <th class="num">Max Payload (kg)</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><b>{container.container_id}</b></td>
                    <td class="num">1</td>
                    <td class="num">1</td>
                    <td class="num">1</td>
                    <td>{container.length} × {container.width} × {container.height}</td>
                    <td class="num">{container.max_payload_weight:,.0f}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # 2. Product / Package Table with matching 3D Color Swatches
    prod_rows_html = []
    for idx, pkg in enumerate(packages, start=1):
        loaded_cnt = 1 if pkg.package_id in placed_ids else 0
        not_loaded_cnt = 1 - loaded_cnt
        vol_m3 = pkg.volume / 1e9
        swatch = color_map[pkg.package_id]
        rot_label = "Yes" if pkg.can_rotate else "Locked"
        prod_rows_html.append(
            f"<tr>"
            f"<td><b>{pkg.package_id}</b></td>"
            f"<td class='num'>1</td>"
            f"<td class='num'>{loaded_cnt}</td>"
            f"<td class='num'>{not_loaded_cnt}</td>"
            f"<td class='num'>{idx}</td>"
            f"<td class='num'>{pkg.length}</td>"
            f"<td class='num'>{pkg.width}</td>"
            f"<td class='num'>{pkg.height}</td>"
            f"<td class='num'>{vol_m3:.3f}</td>"
            f"<td class='num'>{pkg.weight:.1f}</td>"
            f"<td>{rot_label}</td>"
            f"<td><span class='color-swatch' style='background:{swatch};'></span></td>"
            f"</tr>"
        )

    st.markdown(
        f"""
        <div class="co-table-wrap" style="max-height:245px; overflow-y:auto;">
          <table class="co-table">
            <thead>
              <tr>
                <th>Product</th>
                <th class="num">Qty</th>
                <th class="num">Loaded</th>
                <th class="num">Not loaded</th>
                <th class="num">Seq.</th>
                <th class="num">Length</th>
                <th class="num">Width</th>
                <th class="num">Height</th>
                <th class="num">Volume (m³)</th>
                <th class="num">Weight (kg)</th>
                <th>Rotate</th>
                <th>Color</th>
              </tr>
            </thead>
            <tbody>
              {''.join(prod_rows_html)}
            </tbody>
          </table>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if sum(p.weight for p in packages) > container.max_payload_weight:
        st.warning("Total package weight exceeds container payload capacity; some packages remain unplaced.")

    with st.expander("Package Management (Add or Edit Packages)", expanded=False):
        pm_col1, pm_col2 = st.columns([2.1, 1.1])
        with pm_col1:
            edit_df = pd.DataFrame([
                {
                    "package_id": p.package_id,
                    "length": p.length,
                    "width": p.width,
                    "height": p.height,
                    "weight": p.weight,
                    "can_rotate": p.can_rotate,
                }
                for p in packages
            ])
            edited_df = st.data_editor(
                edit_df,
                hide_index=True,
                num_rows="dynamic",
                width="stretch",
                key="pkg_editor",
            )
            if st.button("Apply Package Edits", use_container_width=False):
                try:
                    updated = [
                        Package(
                            package_id=str(row["package_id"]),
                            length=int(row["length"]),
                            width=int(row["width"]),
                            height=int(row["height"]),
                            weight=float(row["weight"]),
                            can_rotate=bool(row["can_rotate"]),
                        )
                        for row in edited_df.to_dict(orient="records")
                        if str(row.get("package_id", "")).strip()
                    ]
                    if len({p.package_id for p in updated}) != len(updated):
                        st.error("Package IDs must be unique.")
                    elif not updated:
                        st.error("At least one package is required.")
                    else:
                        st.session_state["uploaded_packages"] = updated
                        st.session_state["uploaded_name"] = f"Edited ({len(updated)} pkgs)"
                        st.rerun()
                except Exception as exc:
                    st.error(f"Invalid package specification: {exc}")
        with pm_col2:
            st.markdown("**Quick Add Package**")
            new_id = st.text_input("Package ID", value=f"P{len(packages)+1:02d}")
            qa1, qa2, qa3 = st.columns(3)
            new_l = qa1.number_input("L (mm)", min_value=10, value=800, step=50)
            new_w = qa2.number_input("W (mm)", min_value=10, value=600, step=50)
            new_h = qa3.number_input("H (mm)", min_value=10, value=500, step=50)
            qa4, qa5 = st.columns(2)
            new_wt = qa4.number_input("Weight (kg)", min_value=0.1, value=75.0, step=5.0)
            new_rot = qa5.checkbox("Can rotate", value=True)
            if st.button("Add Package", type="primary", use_container_width=True):
                if any(p.package_id == new_id.strip() for p in packages):
                    st.error(f"Package ID '{new_id}' already exists.")
                else:
                    try:
                        new_pkg = Package(new_id.strip(), int(new_l), int(new_w), int(new_h), float(new_wt), bool(new_rot))
                        st.session_state["uploaded_packages"] = list(packages) + [new_pkg]
                        st.session_state["uploaded_name"] = f"Custom ({len(packages)+1} pkgs)"
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Invalid package: {exc}")

    # 3. Bottom Split: Left Tabbed Panel + Right 3D Viewport
    left_col, right_col = st.columns([1.05, 1.85], gap="medium")

    with left_col:
        with st.container(border=True):
            sub_loads, sub_rules, sub_data = st.tabs(["Loads", "Loading Rules", "Load Data"])

            with sub_loads:
                vol_m3 = active_metrics["valid_packed_volume_mm3"] / 1e9
                vol_pct = active_metrics["utilisation_percent"]
                wt_kg = active_metrics["valid_weight_kg"]
                wt_pct = active_metrics["weight_utilisation_percent"]
                len_used = active_metrics["length_used_mm"]
                len_pct = active_metrics["length_utilisation_percent"]
                n_total = len(packages)
                n_packed = active_metrics["valid_packages"]
                n_unplaced = n_total - n_packed
                feas_badge = (
                    '<span class="co-pill-pass">PASS</span>'
                    if active_metrics["feasible"]
                    else '<span class="co-pill-fail">FAIL</span>'
                )
                seed_text = (
                    f"Seed {active_item['details']['seed']}"
                    if active_key == "hybrid"
                    else "Deterministic"
                )

                st.markdown(
                    f"""
                    <div style="margin-top:0.4rem;">
                      <div class="co-kv-row">
                        <div class="co-kv-label">Container load</div>
                        <div class="co-kv-boxes">
                          <div class="co-kv-box"><span>{preset_name}</span></div>
                        </div>
                      </div>
                      <div class="co-kv-row">
                        <div class="co-kv-label">Units / Packed / Left</div>
                        <div class="co-kv-boxes">
                          <div class="co-kv-box"><span>{n_total}</span><span class="co-kv-unit">tot</span></div>
                          <div class="co-kv-box"><span>{n_packed}</span><span class="co-kv-unit">in</span></div>
                          <div class="co-kv-box"><span>{n_unplaced}</span><span class="co-kv-unit">out</span></div>
                        </div>
                      </div>
                      <div class="co-kv-row">
                        <div class="co-kv-label">Loaded volume</div>
                        <div class="co-kv-boxes">
                          <div class="co-kv-box"><span>{vol_m3:.2f}</span><span class="co-kv-unit">m³</span></div>
                          <div class="co-kv-box"><span>{vol_pct:.2f}</span><span class="co-kv-unit">%</span></div>
                        </div>
                      </div>
                      <div class="co-kv-row">
                        <div class="co-kv-label">Loaded weight</div>
                        <div class="co-kv-boxes">
                          <div class="co-kv-box"><span>{wt_kg:,.1f}</span><span class="co-kv-unit">kg</span></div>
                          <div class="co-kv-box"><span>{wt_pct:.2f}</span><span class="co-kv-unit">%</span></div>
                        </div>
                      </div>
                      <div class="co-kv-row">
                        <div class="co-kv-label">Gross weight</div>
                        <div class="co-kv-boxes">
                          <div class="co-kv-box"><span>{wt_kg:,.1f}</span><span class="co-kv-unit">kg</span></div>
                        </div>
                      </div>
                      <div class="co-kv-row">
                        <div class="co-kv-label">Length used</div>
                        <div class="co-kv-boxes">
                          <div class="co-kv-box"><span>{len_used:,}</span><span class="co-kv-unit">mm</span></div>
                          <div class="co-kv-box"><span>{len_pct:.2f}</span><span class="co-kv-unit">%</span></div>
                        </div>
                      </div>
                      <div class="co-kv-row">
                        <div class="co-kv-label">Solver / Feasibility</div>
                        <div class="co-kv-boxes">
                          <div class="co-kv-box"><span>{active_item['label']} ({seed_text})</span></div>
                          <div class="co-kv-box" style="flex:0.45; justify-content:center;">{feas_badge}</div>
                        </div>
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                b1, b2 = st.columns(2)
                with b1:
                    if st.button("Run Classical FFD", type="primary", use_container_width=True):
                        t0 = time.perf_counter()
                        pl, unplaced = first_fit_decreasing(container, packages)
                        st.session_state["classical"] = {
                            "placements": pl,
                            "unplaced": unplaced,
                            "runtime": time.perf_counter() - t0,
                            "label": "Classical FFD",
                        }
                        st.session_state["active_method"] = "classical"
                        st.rerun()
                with b2:
                    if st.button("Run Hybrid QUBO + SA", use_container_width=True):
                        with st.spinner("Building QUBO & running simulated annealing..."):
                            pl, details = run_hybrid(
                                container,
                                packages,
                                seed=int(st.session_state["seed"]),
                                num_reads=int(st.session_state["reads"]),
                                max_candidates_per_package=int(st.session_state["max_candidates"]),
                            )
                            st.session_state["hybrid"] = {
                                "placements": pl,
                                "details": details,
                                "runtime": details["total_sec"],
                                "label": "Hybrid QUBO + SA",
                            }
                            st.session_state["active_method"] = "hybrid"
                            st.rerun()

                if "hybrid" in st.session_state:
                    chosen_view = st.radio(
                        "Inspect arrangement",
                        ["classical", "hybrid"],
                        index=0 if active_key == "classical" else 1,
                        format_func=lambda k: "Classical FFD" if k == "classical" else "Hybrid QUBO + SA",
                        horizontal=True,
                    )
                    if chosen_view != st.session_state["active_method"]:
                        st.session_state["active_method"] = chosen_view
                        st.rerun()

            with sub_rules:
                st.session_state["seed"] = st.number_input("Random seed (reproducible)", min_value=0, value=int(st.session_state["seed"]), step=1)
                st.session_state["reads"] = st.slider("Annealing reads", min_value=10, max_value=200, value=int(st.session_state["reads"]), step=10)
                st.session_state["max_candidates"] = st.slider("Candidates per package", min_value=2, max_value=12, value=int(st.session_state["max_candidates"]))

                if preset_name == "Custom Container":
                    cc1, cc2 = st.columns(2)
                    with cc1:
                        st.session_state["custom_len"] = st.number_input("Length (mm)", min_value=100, value=c_len, step=100)
                        st.session_state["custom_hgt"] = st.number_input("Height (mm)", min_value=100, value=c_hgt, step=50)
                    with cc2:
                        st.session_state["custom_wid"] = st.number_input("Width (mm)", min_value=100, value=c_wid, step=50)
                        st.session_state["custom_wgt"] = st.number_input("Max payload (kg)", min_value=1.0, value=c_wgt, step=500.0)

                st.markdown("**Constraint Validation Status**")
                st.write(
                    f"- Boundary violations: `{active_metrics['boundary_violations']}`\n"
                    f"- Overlap violations: `{active_metrics['overlap_violations']}`\n"
                    f"- Weight violation: `{active_metrics['weight_violation']}`\n"
                    f"- Elevated boxes without vertical support (diagnostic only): `{active_metrics['unsupported_placements']}`"
                )
                if "hybrid" in st.session_state:
                    hd = st.session_state["hybrid"]["details"]
                    rs = hd.get("repair_stats", {})
                    st.markdown("**Hybrid QUBO & Solver Telemetry**")
                    st.write(
                        f"- Energy: `{hd.get('energy')}` | Candidates: `{hd.get('candidates')}` | "
                        f"Vars/Edges: `{hd.get('qubo_variables')}/{hd.get('qubo_interactions')}`\n"
                        f"- Timings (s): cand `{hd.get('candidate_generation_sec', 0):.4f}`, "
                        f"build `{hd.get('qubo_build_sec', 0):.4f}`, "
                        f"solver `{hd.get('solver_sec', 0):.4f}`, "
                        f"repair `{hd.get('repair_sec', 0):.4f}`\n"
                        f"- Repair: dropped `{rs.get('qubo_dropped_count', 0)}`, added `{rs.get('repair_added_count', 0)}`"
                    )
                st.caption(
                    "Note: CargoOpt3D models axis-aligned cuboids, orthogonal rotations, non-overlap, "
                    "bounds, and scalar payload weight. It does not model gravity, load-bearing, "
                    "centre of gravity, or lashing. Simulated annealing runs on classical CPU."
                )

            with sub_data:
                comp_rows = []
                for k in ["classical", "hybrid"]:
                    if k in st.session_state:
                        item = st.session_state[k]
                        m = validate_packing(container, packages, item["placements"])
                        comp_rows.append({
                            "Method": item["label"],
                            "Packed": f"{m['valid_packages']}/{len(packages)}",
                            "Util (%)": round(m["utilisation_percent"], 2),
                            "Runtime (s)": round(item["runtime"], 4),
                            "Feasible": m["feasible"],
                        })
                st.dataframe(pd.DataFrame(comp_rows), hide_index=True, width="stretch")

                if active_placements:
                    pl_df = pd.DataFrame([
                        {
                            "Package": p.package_id,
                            "X": p.x, "Y": p.y, "Z": p.z,
                            "L": p.length, "W": p.width, "H": p.height,
                        }
                        for p in active_placements
                    ])
                    st.dataframe(pl_df, hide_index=True, height=180, width="stretch")

                d1, d2, d3 = st.columns(3)
                with d1:
                    st.download_button(
                        "Packing JSON",
                        data=json.dumps(
                            {"container": container.__dict__, "placements": [p.__dict__ for p in active_placements]},
                            indent=2,
                        ),
                        file_name=f"{active_key}_packing.json",
                        mime="application/json",
                        use_container_width=True,
                    )
                with d2:
                    st.download_button(
                        "Comparison CSV",
                        data=pd.DataFrame(comp_rows).to_csv(index=False),
                        file_name="cargoopt3d_comparison.csv",
                        mime="text/csv",
                        use_container_width=True,
                    )
                with d3:
                    meta_path = ROOT / "results" / "experiment_metadata.json"
                    meta_data = meta_path.read_text(encoding="utf-8") if meta_path.exists() else json.dumps(backend_status, indent=2)
                    st.download_button(
                        "Metadata JSON",
                        data=meta_data,
                        file_name="experiment_metadata.json",
                        mime="application/json",
                        use_container_width=True,
                    )

    with right_col:
        with st.container(border=True):
            cam_col1, cam_col2 = st.columns([2.2, 1.8])
            with cam_col1:
                st.markdown(f"**3D Container View — {active_item['label']}**")
            with cam_col2:
                camera_preset = st.radio(
                    "View angle",
                    list(CAMERA_PRESETS.keys()),
                    horizontal=True,
                    label_visibility="collapsed",
                )
            fig = packing_figure(
                container,
                active_placements,
                color_map=color_map,
                camera_preset=camera_preset,
            )
            st.plotly_chart(fig, width="stretch")
            st.markdown(
                f"""
                <div class="co-footer-bar">
                  <span><b>Method:</b> {active_item['label']}</span>
                  <span><b>To load:</b> {len(packages)}</span>
                  <span><b>Loaded:</b> {active_metrics['valid_packages']}</span>
                  <span><b>Volume:</b> {active_metrics['valid_packed_volume_mm3']/1e9:.2f} m³ ({active_metrics['utilisation_percent']:.2f}%)</span>
                  <span><b>Weight:</b> {active_metrics['valid_weight_kg']:,.1f} kg</span>
                  <span><b>Status:</b> {'All feasible' if active_metrics['feasible'] else 'Violation'}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )


# ==============================================================================
# TAB 2: PQC CLIENT-SERVER DEMO (ML-KEM-768 + AES-256-GCM + ML-DSA-65)
# ==============================================================================
with pqc_tab:
    st.markdown("#### Post-Quantum Client-Server Manifest Transfer")
    st.caption(
        "Demonstrates ML-KEM-768 (FIPS 203) shared-secret establishment, HKDF-SHA256 + AES-256-GCM "
        "authenticated encryption, and ML-DSA-65 (FIPS 204) envelope signing & tamper rejection over HTTP."
    )

    pqc_c1, pqc_c2 = st.columns([1.15, 1.85], gap="medium")
    with pqc_c1:
        with st.container(border=True):
            st.markdown("**Session Controls**")
            tamper_choice = st.selectbox(
                "Simulated network attack / tamper vector",
                [
                    "none",
                    "ciphertext",
                    "signature",
                    "kem_ciphertext",
                    "aad",
                    "nonce",
                    "untrusted_signer",
                ],
                format_func=lambda x: {
                    "none": "None — Authentic transmission",
                    "ciphertext": "Tamper AES-GCM ciphertext (1 byte flipped)",
                    "signature": "Tamper ML-DSA-65 signature (1 byte flipped)",
                    "kem_ciphertext": "Tamper ML-KEM-768 ciphertext (1 byte flipped)",
                    "aad": "Tamper Associated Authenticated Data (AAD)",
                    "nonce": "Tamper AES-GCM nonce",
                    "untrusted_signer": "Sign with rogue / untrusted ML-DSA key",
                }[x],
            )
            st.write(f"Current manifest payload: `{len(canonical_json_bytes(active_manifest)):,} bytes` ({len(active_placements)} placements)")

            if st.button("Establish Shared Secret & Transmit Manifest", type="primary", use_container_width=True):
                try:
                    sender_pk, sender_sk = sig_keygen()
                    recipient_pk, recipient_sk = kem_keygen()
                    with running_server({"cargoopt3d-dispatcher": sender_pk}, (recipient_pk, recipient_sk)) as (_, url):
                        session_res = run_client_session(
                            url,
                            active_manifest,
                            sender_sk,
                            tamper_mode=None if tamper_choice == "none" else tamper_choice,
                        )
                    st.session_state["pqc_session_res"] = session_res
                except Exception as exc:
                    st.error(f"PQC demonstration unavailable in this environment: {exc}")
                    st.info("Install liboqs and liboqs-python (`pip install -r requirements-pqc.txt`) to run live ML-KEM/ML-DSA operations.")

    with pqc_c2:
        with st.container(border=True):
            res = st.session_state.get("pqc_session_res")
            if not res:
                st.info("Click **Establish Shared Secret & Transmit Manifest** to run a live localhost ML-KEM + ML-DSA client-server handshake.")
            else:
                if res["accepted"]:
                    st.success(f"HTTP {res['http_status']} — ACCEPTED (`{res['stage']}`)")
                else:
                    st.error(f"HTTP {res['http_status']} — REJECTED at `{res['stage']}`: {res['error']}")

                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Shared Secret Match", "YES" if res["shared_secret_match"] else "NO")
                m2.metric("Plaintext Size", f"{res['seal_details']['plaintext_bytes']:,} B")
                m3.metric("Envelope Size", f"{res['seal_details']['envelope_json_bytes']:,} B")
                m4.metric("Submit RTT", f"{res['submit_rtt_ms']:.2f} ms")

                st.markdown("**Cryptographic Telemetry**")
                st.json({
                    "server_kem_pk_bytes": res["server_kem_pk_bytes"],
                    "server_kem_pk_sha256": res["server_kem_fingerprint"][:24] + "...",
                    "client_shared_secret_sha256": res["client_shared_secret_sha256"][:24] + "...",
                    "server_shared_secret_sha256": (res["server_shared_secret_sha256"][:24] + "...") if res["server_shared_secret_sha256"] else None,
                    "kem_ciphertext_bytes": res["seal_details"]["kem_ciphertext_bytes"],
                    "mldsa_signature_bytes": res["seal_details"]["signature_bytes"],
                    "client_seal_ms": res["seal_details"]["total_seal_ms"],
                    "server_open_ms": res["server_response"].get("server_total_ms"),
                })


# ==============================================================================
# TAB 3: PERFORMANCE STUDY & RESEARCH REPORT
# ==============================================================================
with bench_tab:
    st.markdown("#### Experimental Performance Study & Research Report")

    prim_path = ROOT / "results" / "pqc_benchmark.csv"
    scale_path = ROOT / "results" / "pqc_manifest_scaling.csv"
    cs_path = ROOT / "results" / "pqc_client_server_benchmark.csv"
    cargo_path = ROOT / "results" / "cargoopt3d_benchmark.csv"
    setup_path = ROOT / "results" / "experimental_setup.json"
    report_path = ROOT / "reports" / "RESEARCH_REPORT.md"

    if prim_path.exists() and scale_path.exists():
        prim_df = pd.read_csv(prim_path)
        scale_df = pd.read_csv(scale_path)

        ch1, ch2 = st.columns(2)
        with ch1:
            fig_lat = px.bar(
                prim_df,
                x="operation",
                y="mean_ms",
                color="family",
                error_y="stdev_ms",
                title="Primitive Operation Latency (ms)",
                template="plotly_white",
            )
            fig_lat.update_layout(xaxis_tickangle=-30, height=360, margin=dict(b=90))
            st.plotly_chart(fig_lat, width="stretch")
        with ch2:
            fig_ov = px.line(
                scale_df,
                x="package_count",
                y=["plaintext_bytes", "pqc_envelope_json_bytes", "classical_envelope_json_bytes"],
                markers=True,
                title="Communication Overhead Scaling vs Manifest Size (bytes)",
                template="plotly_white",
            )
            fig_ov.update_layout(height=360)
            st.plotly_chart(fig_ov, width="stretch")

        with st.expander("Primitive Latency, Memory & Key/Signature Sizes Table", expanded=True):
            st.dataframe(prim_df, hide_index=True, width="stretch")
        with st.expander("Manifest Size Scaling & Communication Overhead Table"):
            st.dataframe(scale_df, hide_index=True, width="stretch")
        if cs_path.exists():
            with st.expander("Client-Server Localhost Round-Trip Benchmark"):
                st.dataframe(pd.read_csv(cs_path), hide_index=True, width="stretch")
        if cargo_path.exists():
            with st.expander("CargoOpt3D Multi-Scenario Optimiser Benchmark"):
                st.dataframe(pd.read_csv(cargo_path), hide_index=True, width="stretch")
        if setup_path.exists():
            with st.expander("Experimental Hardware & Software Setup"):
                st.json(json.loads(setup_path.read_text(encoding="utf-8")))
    else:
        st.info("Run `python -m experiments.benchmark_pqc` and `python -m src.evaluation.benchmark` to populate benchmark results.")

    st.divider()
    if report_path.exists():
        st.markdown(report_path.read_text(encoding="utf-8"))
    else:
        st.info("Research report will appear here once generated at `reports/RESEARCH_REPORT.md`.")


# ==============================================================================
# TAB 4: EXPERIMENTAL BENCHMARKING (DAY 4 CLASSICAL VS HYBRID STUDY)
# ==============================================================================
with exp_tab:
    st.markdown("#### Reproducible Experimental Benchmarking: Classical FFD vs Hybrid QUBO + SA")
    backend_meta = detect_solver_backend("simulated_annealing")
    st.caption(
        f"Backend: **{backend_meta['solver_backend']}** — {backend_meta['backend_note']}"
    )

    exp_left, exp_right = st.columns([1.05, 2.15], gap="medium")
    with exp_left:
        with st.container(border=True):
            st.markdown("**Experiment Configuration**")
            dataset_choice = st.selectbox(
                "Dataset selection",
                [
                    "all_builtin",
                    "small_10",
                    "medium_15",
                    "large_20",
                    "active_custom",
                ],
                format_func=lambda x: {
                    "all_builtin": "All 3 Built-in Scenarios (10, 15, 20 pkgs)",
                    "small_10": "Small (10 packages)",
                    "medium_15": "Medium (15 packages, tight payload)",
                    "large_20": "Larger (20 packages, tight payload)",
                    "active_custom": f"Active / Uploaded Dataset ({len(packages)} pkgs)",
                }[x],
            )
            exp_repeats = st.slider("Hybrid repeated runs per scenario", min_value=5, max_value=15, value=5, step=1)
            exp_reads = st.slider("Simulated annealing reads", min_value=10, max_value=200, value=50, step=10, key="exp_reads")
            exp_cands = st.slider("Candidates per package", min_value=2, max_value=12, value=8, step=1, key="exp_cands")

            run_exp_btn = st.button("Run Experiments", type="primary", use_container_width=True)

            if run_exp_btn:
                progress_bar = st.progress(0.0, text="Preparing reproducible experiment suite...")
                all_records = []
                if dataset_choice == "all_builtin":
                    targets = list(SCENARIO_SPECS.keys())
                    total_scenarios = len(targets)
                    for s_idx, sid in enumerate(targets):
                        s_label, s_container, s_pkgs = load_scenario(sid, base_dir=ROOT)

                        def _cb(step, total, msg, base_idx=s_idx, n_sc=total_scenarios):
                            frac = (base_idx + (step / max(1, total))) / n_sc
                            progress_bar.progress(min(1.0, frac), text=msg)

                        all_records.extend(
                            run_dataset_experiment(
                                dataset_id=sid,
                                dataset_label=s_label,
                                container=s_container,
                                packages=s_pkgs,
                                repeats=int(exp_repeats),
                                num_reads=int(exp_reads),
                                max_candidates_per_package=int(exp_cands),
                                progress_callback=_cb,
                            )
                        )
                elif dataset_choice == "active_custom":
                    def _cb_custom(step, total, msg):
                        progress_bar.progress(min(1.0, step / max(1, total)), text=msg)

                    all_records = run_dataset_experiment(
                        dataset_id="custom_active",
                        dataset_label=dataset_label,
                        container=container,
                        packages=packages,
                        repeats=int(exp_repeats),
                        num_reads=int(exp_reads),
                        max_candidates_per_package=int(exp_cands),
                        progress_callback=_cb_custom,
                    )
                else:
                    s_label, s_container, s_pkgs = load_scenario(dataset_choice, base_dir=ROOT)

                    def _cb_one(step, total, msg):
                        progress_bar.progress(min(1.0, step / max(1, total)), text=msg)

                    all_records = run_dataset_experiment(
                        dataset_id=dataset_choice,
                        dataset_label=s_label,
                        container=s_container,
                        packages=s_pkgs,
                        repeats=int(exp_repeats),
                        num_reads=int(exp_reads),
                        max_candidates_per_package=int(exp_cands),
                        progress_callback=_cb_one,
                    )

                exp_summary = summarize_experiments(all_records)
                exp_insights = generate_experiment_insights(all_records, exp_summary)
                persist_experiment_bundle(all_records, exp_summary, exp_insights, out_dir=ROOT / "results")
                st.session_state["exp_bundle"] = {
                    "runs": all_records,
                    "summary": exp_summary,
                    "insights": exp_insights,
                }
                progress_bar.progress(1.0, text="Experiments completed and saved to results/.")

    # Load from session state or persisted results/benchmark_summary.json
    exp_bundle = st.session_state.get("exp_bundle")
    summary_json_path = ROOT / "results" / "benchmark_summary.json"
    if exp_bundle is None and summary_json_path.exists():
        try:
            exp_bundle = json.loads(summary_json_path.read_text(encoding="utf-8"))
        except Exception:
            exp_bundle = None

    with exp_right:
        if not exp_bundle or not exp_bundle.get("runs"):
            st.info("Select a dataset configuration and click **Run Experiments** to evaluate Classical FFD vs Hybrid QUBO + SA.")
        else:
            runs_df = pd.DataFrame(exp_bundle["runs"])
            sum_df = pd.DataFrame(exp_bundle["summary"])
            insights_data = exp_bundle.get("insights", {})

            # Statistical Comparison Table
            st.markdown("**Statistical Performance Summary (Post-Repair & Independent Validation)**")
            display_cols = [
                "dataset_label", "algorithm", "runs_succeeded", "feasible_runs",
                "mean_packages_packed", "best_packages_packed",
                "mean_utilisation_pct", "best_utilisation_pct", "stdev_utilisation_pct",
                "mean_weight_utilisation_pct", "mean_runtime_sec", "best_runtime_sec",
                "mean_candidates", "mean_qubo_variables", "mean_qubo_interactions",
                "repair_modified_runs",
            ]
            available_cols = [c for c in display_cols if c in sum_df.columns]
            st.dataframe(sum_df[available_cols], hide_index=True, width="stretch")

            # Export buttons
            ex1, ex2 = st.columns(2)
            with ex1:
                st.download_button(
                    "Export Summary CSV",
                    data=sum_df.to_csv(index=False),
                    file_name="benchmark_summary.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
            with ex2:
                st.download_button(
                    "Export Full Results JSON",
                    data=json.dumps(exp_bundle, indent=2),
                    file_name="benchmark_summary.json",
                    mime="application/json",
                    use_container_width=True,
                )

    if exp_bundle and exp_bundle.get("runs"):
        runs_df = pd.DataFrame(exp_bundle["runs"])
        sum_df = pd.DataFrame(exp_bundle["summary"])
        insights_data = exp_bundle.get("insights", {})
        ok_df = runs_df[runs_df["status"] == "success"].copy()

        # Visual Analytics (Plotly)
        st.markdown("##### Comparative Visual Analytics")
        vc1, vc2 = st.columns(2)
        with vc1:
            fig_bar = px.bar(
                sum_df,
                x="dataset_label",
                y="mean_utilisation_pct",
                color="algorithm",
                barmode="group",
                error_y="stdev_utilisation_pct",
                title="Mean Volume Utilisation (%): Classical FFD vs Hybrid QUBO + SA",
                template="plotly_white",
                color_discrete_map={"Classical FFD": "#0d9488", "Hybrid QUBO + SA": "#3b82f6"},
            )
            fig_bar.update_layout(height=340, margin=dict(t=40, b=40))
            st.plotly_chart(fig_bar, width="stretch")
        with vc2:
            hy_ok_df = ok_df[ok_df["algorithm"] == "Hybrid QUBO + SA"]
            if not hy_ok_df.empty:
                fig_box = px.box(
                    hy_ok_df,
                    x="dataset_label",
                    y="volume_utilisation_percent",
                    points="all",
                    title="Repeated Hybrid Utilisation Distribution Across Seeds (%)",
                    template="plotly_white",
                    color_discrete_sequence=["#3b82f6"],
                )
                fig_box.update_layout(height=340, margin=dict(t=40, b=40))
                st.plotly_chart(fig_box, width="stretch")

        vc3, vc4 = st.columns(2)
        with vc3:
            fig_rt = px.bar(
                sum_df,
                x="dataset_label",
                y="mean_runtime_sec",
                color="algorithm",
                barmode="group",
                title="Mean Total Execution Time (seconds)",
                template="plotly_white",
                color_discrete_map={"Classical FFD": "#0d9488", "Hybrid QUBO + SA": "#3b82f6"},
            )
            fig_rt.update_layout(height=340, margin=dict(t=40, b=40))
            st.plotly_chart(fig_rt, width="stretch")
        with vc4:
            if not ok_df.empty:
                pkg_dist = ok_df.groupby(["dataset_label", "algorithm"], as_index=False)[
                    ["packages_packed", "packages_rejected"]
                ].mean()
                pkg_melt = pkg_dist.melt(
                    id_vars=["dataset_label", "algorithm"],
                    value_vars=["packages_packed", "packages_rejected"],
                    var_name="Status",
                    value_name="Packages",
                )
                fig_pkg = px.bar(
                    pkg_melt,
                    x="dataset_label",
                    y="Packages",
                    color="Status",
                    facet_col="algorithm",
                    title="Mean Package Loading Distribution (Packed vs Rejected)",
                    template="plotly_white",
                    color_discrete_map={"packages_packed": "#16a34a", "packages_rejected": "#ef4444"},
                )
                fig_pkg.update_layout(height=340, margin=dict(t=50, b=40))
                st.plotly_chart(fig_pkg, width="stretch")

        # 3D Arrangement Comparison (Reusing packing_figure)
        st.markdown("##### 3D Loading Arrangement Comparison")
        dataset_options = list(dict.fromkeys(runs_df["dataset_id"].tolist()))
        d3_c1, d3_c2 = st.columns([1.2, 2.0])
        with d3_c1:
            sel_ds = st.selectbox(
                "Scenario for 3D comparison",
                dataset_options,
                format_func=lambda sid: next(
                    (r["dataset_label"] for r in exp_bundle["runs"] if r["dataset_id"] == sid),
                    sid,
                ),
            )
            arr_choice = st.radio(
                "Select loading arrangement",
                ["classical", "best_hybrid", "mean_hybrid"],
                format_func=lambda k: {
                    "classical": "Classical FFD arrangement",
                    "best_hybrid": "Best Hybrid QUBO + SA run",
                    "mean_hybrid": "Mean-performing Hybrid run",
                }[k],
            )
            arr_map = select_3d_arrangements(exp_bundle["runs"], sel_ds)
            chosen_rec = arr_map.get(arr_choice)
            if chosen_rec:
                st.metric("Volume Utilisation", f"{chosen_rec['volume_utilisation_percent']:.2f}%")
                st.metric("Packages Packed", f"{chosen_rec['packages_packed']}/{chosen_rec['packages_total']}")
                st.metric("Runtime", f"{chosen_rec['total_runtime_sec']:.4f} s")
                st.caption(
                    f"Seed: `{chosen_rec['random_seed']}` | Feasible: `{chosen_rec['feasible']}` | "
                    f"Repair added: `{chosen_rec.get('repair_added_count', 0)}`"
                )
        with d3_c2:
            if chosen_rec and chosen_rec.get("placements"):
                rec_container = Container(
                    chosen_rec["container_id"],
                    int(chosen_rec["container_length_mm"]),
                    int(chosen_rec["container_width_mm"]),
                    int(chosen_rec["container_height_mm"]),
                    float(chosen_rec["container_max_payload_kg"]),
                )
                rec_placements = [Placement(**p) for p in chosen_rec["placements"]]
                fig_3d_cmp = packing_figure(
                    rec_container,
                    rec_placements,
                    title=f"{chosen_rec['dataset_label']} — {chosen_rec['algorithm']}",
                )
                st.plotly_chart(fig_3d_cmp, width="stretch")
            else:
                st.warning("No successful placement record available for this selection.")

        # Automatic Research Insights
        if insights_data:
            st.markdown("##### Automatic Research Insights")
            for bullet in insights_data.get("bullets", []):
                st.markdown(f"- {bullet}")
            if insights_data.get("scaling_interpretation"):
                st.info(insights_data["scaling_interpretation"])
            if insights_data.get("overall_verdict"):
                st.markdown(f"**Overall Assessment:** {insights_data['overall_verdict']}")

        # Experiment History Table
        with st.expander("Individual Experiment Run History & Failure Log"):
            hist_cols = [
                "experiment_id", "dataset_id", "algorithm", "random_seed",
                "packages_packed", "packages_rejected", "volume_utilisation_percent",
                "weight_utilisation_percent", "total_runtime_sec", "solver_sec",
                "candidate_count", "qubo_variables", "qubo_interactions",
                "repair_added_count", "qubo_dropped_count", "feasible", "status", "error",
            ]
            st.dataframe(runs_df[[c for c in hist_cols if c in runs_df.columns]], hide_index=True, width="stretch")
