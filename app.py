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
from src.feasibility import validate_packing
from src.hybrid.solver import run_hybrid
from src.io_utils import load_packages, packages_from_upload
from src.models import Container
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


_ensure_session_defaults()

# Load packages (sample or uploaded)
sample_packages = load_packages(ROOT / "data" / "sample_packages.json")
if "uploaded_packages" in st.session_state and st.session_state["uploaded_packages"] is not None:
    packages = st.session_state["uploaded_packages"]
    dataset_label = st.session_state.get("uploaded_name", "Uploaded dataset")
else:
    packages = sample_packages
    dataset_label = "Sample dataset (12 packages)"

color_map = package_color_map(packages)

# Top Header Bar
h_left, h_mid, h_btn1, h_btn2 = st.columns([3.2, 2.2, 1.3, 1.3])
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
    st.caption(f"Active dataset: **{dataset_label}**")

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
        imp_c1, imp_c2 = st.columns([3, 1])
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
            if st.button("Reset to Sample Dataset", use_container_width=True):
                st.session_state["uploaded_packages"] = None
                st.session_state["uploaded_name"] = "Sample dataset"
                st.session_state["show_importer"] = False
                st.rerun()

# Top-level Navigation Tabs
main_tab, pqc_tab, bench_tab = st.tabs([
    "Container Load",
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

                d1, d2 = st.columns(2)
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
