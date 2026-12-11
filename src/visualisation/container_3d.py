"""Plotly 3D cuboid visualisation styled like an enterprise container load planner."""
import plotly.graph_objects as go

PALETTE = [
    "#76e035",  # lime green
    "#22b8f5",  # sky blue
    "#fbbf24",  # amber gold
    "#ef4444",  # coral red
    "#8b5cf6",  # violet
    "#14b8a6",  # teal
    "#f97316",  # orange
    "#ec4899",  # rose
    "#3b82f6",  # royal blue
    "#10b981",  # emerald
    "#6366f1",  # indigo
    "#eab308",  # yellow
]

CAMERA_PRESETS = {
    "Isometric": dict(eye=dict(x=1.6, y=-1.6, z=1.15)),
    "Top": dict(eye=dict(x=0.0, y=0.0, z=2.35), up=dict(x=0, y=1, z=0)),
    "Front": dict(eye=dict(x=2.3, y=0.0, z=0.25)),
    "Side": dict(eye=dict(x=0.0, y=-2.3, z=0.25)),
}


def package_color_map(packages) -> dict[str, str]:
    """Return a deterministic mapping from package_id to hex color."""
    return {
        pkg.package_id: PALETTE[idx % len(PALETTE)]
        for idx, pkg in enumerate(packages)
    }


def _cuboid_vertices(x, y, z, dx, dy, dz):
    return [
        (x, y, z), (x + dx, y, z), (x + dx, y + dy, z), (x, y + dy, z),
        (x, y, z + dz), (x + dx, y, z + dz), (x + dx, y + dy, z + dz), (x, y + dy, z + dz),
    ]


def _edge_trace_points(vertices):
    edges = [
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ]
    xs, ys, zs = [], [], []
    for a, b in edges:
        xs.extend([vertices[a][0], vertices[b][0], None])
        ys.extend([vertices[a][1], vertices[b][1], None])
        zs.extend([vertices[a][2], vertices[b][2], None])
    return xs, ys, zs


def packing_figure(container, placements, title="", color_map=None,
                   camera_preset="Isometric", show_labels=True):
    fig = go.Figure()

    # Container wireframe (subtle crisp gray)
    cv = _cuboid_vertices(0, 0, 0, container.length, container.width, container.height)
    cx, cy, cz = _edge_trace_points(cv)
    fig.add_trace(go.Scatter3d(
        x=cx, y=cy, z=cz,
        mode="lines",
        line=dict(color="#94a3b8", width=3),
        showlegend=False,
        hoverinfo="skip",
    ))

    # Subtle floor plane for visual grounding
    fig.add_trace(go.Mesh3d(
        x=[0, container.length, container.length, 0],
        y=[0, 0, container.width, container.width],
        z=[0, 0, 0, 0],
        i=[0, 0], j=[1, 2], k=[2, 3],
        color="#f1f5f9",
        opacity=0.65,
        showlegend=False,
        hoverinfo="skip",
    ))

    all_edge_x, all_edge_y, all_edge_z = [], [], []

    for i, p in enumerate(placements):
        v = _cuboid_vertices(p.x, p.y, p.z, p.length, p.width, p.height)
        ii = [0, 0, 4, 4, 0, 0, 1, 1, 0, 0, 3, 3]
        jj = [1, 2, 5, 6, 1, 5, 2, 6, 4, 5, 2, 6]
        kk = [2, 3, 6, 7, 5, 4, 6, 5, 5, 7, 6, 7]
        color = (color_map or {}).get(p.package_id, PALETTE[i % len(PALETTE)])
        fig.add_trace(go.Mesh3d(
            x=[q[0] for q in v],
            y=[q[1] for q in v],
            z=[q[2] for q in v],
            i=ii, j=jj, k=kk,
            color=color,
            opacity=0.95,
            name=p.package_id,
            showlegend=False,
            hovertext=(
                f"<b>{p.package_id}</b><br>"
                f"Origin: ({p.x}, {p.y}, {p.z}) mm<br>"
                f"Placed dims: {p.length} × {p.width} × {p.height} mm"
            ),
            hoverinfo="text",
            flatshading=True,
            lighting=dict(ambient=0.72, diffuse=0.65, specular=0.12, roughness=0.7),
        ))

        ex, ey, ez = _edge_trace_points(v)
        all_edge_x.extend(ex)
        all_edge_y.extend(ey)
        all_edge_z.extend(ez)

    # Draw crisp dark cuboid outlines in a single combined trace for speed and sharpness.
    if all_edge_x:
        fig.add_trace(go.Scatter3d(
            x=all_edge_x, y=all_edge_y, z=all_edge_z,
            mode="lines",
            line=dict(color="#1e293b", width=2.2),
            showlegend=False,
            hoverinfo="skip",
        ))

    if show_labels and placements:
        fig.add_trace(go.Scatter3d(
            x=[p.x + p.length / 2.0 for p in placements],
            y=[p.y + p.width / 2.0 for p in placements],
            z=[p.z + p.height + 20.0 for p in placements],
            mode="text",
            text=[p.package_id for p in placements],
            textfont=dict(size=10, color="#0f172a"),
            showlegend=False,
            hoverinfo="skip",
        ))

    axis_common = dict(
        showbackground=False,
        gridcolor="#e2e8f0",
        zerolinecolor="#cbd5e1",
        linecolor="#94a3b8",
        tickfont=dict(size=10, color="#64748b"),
        title_font=dict(size=11, color="#475569"),
    )

    camera = CAMERA_PRESETS.get(camera_preset, CAMERA_PRESETS["Isometric"])
    fig.update_layout(
        title=dict(text=title, font=dict(size=14, color="#0f172a")) if title else None,
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        scene=dict(
            bgcolor="#ffffff",
            xaxis=dict(title="Length (mm)", range=[0, container.length], **axis_common),
            yaxis=dict(title="Width (mm)", range=[0, container.width], **axis_common),
            zaxis=dict(title="Height (mm)", range=[0, container.height], **axis_common),
            aspectmode="data",
            camera=camera,
        ),
        margin=dict(l=0, r=0, t=24 if title else 8, b=0),
        height=490,
    )
    return fig
