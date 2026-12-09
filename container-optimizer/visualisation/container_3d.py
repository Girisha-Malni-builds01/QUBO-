"""Interactive 3D Plotly container and package cuboid visualisation."""

from __future__ import annotations

from typing import List

import plotly.graph_objects as go

from models.container import ContainerSpec, Placement

# 12 triangles (2 per face) for an axis-aligned cuboid defined by 8 vertices
_BOX_I = [7, 0, 0, 0, 4, 4, 6, 6, 4, 0, 3, 2]
_BOX_J = [3, 4, 1, 2, 5, 6, 5, 2, 0, 1, 6, 3]
_BOX_K = [0, 7, 2, 3, 6, 7, 1, 1, 5, 5, 7, 6]


def _box_vertices(
    x: float, y: float, z: float, dx: float, dy: float, dz: float
) -> tuple[list[float], list[float], list[float]]:
    xs = [x, x + dx, x + dx, x, x, x + dx, x + dx, x]
    ys = [y, y, y + dy, y + dy, y, y, y + dy, y + dy]
    zs = [z, z, z, z, z + dz, z + dz, z + dz, z + dz]
    return xs, ys, zs


def _box_wireframe_coords(
    x: float, y: float, z: float, dx: float, dy: float, dz: float
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    x1, y1, z1 = x + dx, y + dy, z + dz
    edges = [
        ((x, y, z), (x1, y, z)), ((x1, y, z), (x1, y1, z)),
        ((x1, y1, z), (x, y1, z)), ((x, y1, z), (x, y, z)),
        ((x, y, z1), (x1, y, z1)), ((x1, y, z1), (x1, y1, z1)),
        ((x1, y1, z1), (x, y1, z1)), ((x, y1, z1), (x, y, z1)),
        ((x, y, z), (x, y, z1)), ((x1, y, z), (x1, y, z1)),
        ((x1, y1, z), (x1, y1, z1)), ((x, y1, z), (x, y1, z1)),
    ]
    ex: list[float | None] = []
    ey: list[float | None] = []
    ez: list[float | None] = []
    for p0, p1 in edges:
        ex.extend([p0[0], p1[0], None])
        ey.extend([p0[1], p1[1], None])
        ez.extend([p0[2], p1[2], None])
    return ex, ey, ez


def build_container_3d_figure(
    container: ContainerSpec,
    placements: List[Placement],
    title: str = "3D Container Loading Arrangement",
) -> go.Figure:
    """Create an interactive Plotly 3D figure of the container and loaded packages."""
    fig = go.Figure()

    # 1. Translucent container shell to visually distinguish unused space
    cx, cy, cz = _box_vertices(0.0, 0.0, 0.0, container.length, container.width, container.height)
    fig.add_trace(
        go.Mesh3d(
            x=cx,
            y=cy,
            z=cz,
            i=_BOX_I,
            j=_BOX_J,
            k=_BOX_K,
            color="#CBD5E1",
            opacity=0.08,
            name="Unused Container Space",
            hoverinfo="skip",
            showscale=False,
        )
    )

    # 2. Crisp container outer wireframe
    wx, wy, wz = _box_wireframe_coords(
        0.0, 0.0, 0.0, container.length, container.width, container.height
    )
    fig.add_trace(
        go.Scatter3d(
            x=wx,
            y=wy,
            z=wz,
            mode="lines",
            line=dict(color="#1E293B", width=4),
            name=f"Container ({container.length:.2f}×{container.width:.2f}×{container.height:.2f} m)",
            hoverinfo="skip",
        )
    )

    # 3. Loaded package cuboids + edge outlines
    edge_x: list[float | None] = []
    edge_y: list[float | None] = []
    edge_z: list[float | None] = []
    seen_legend_pkgs: set[str] = set()

    for p in placements:
        vx, vy, vz = _box_vertices(p.x, p.y, p.z, p.dx, p.dy, p.dz)
        hover_text = (
            f"<b>{p.item_id}</b> (Type: {p.package_id})<br>"
            f"Coords (x,y,z): ({p.x:.2f}, {p.y:.2f}, {p.z:.2f}) m<br>"
            f"Placed Size: {p.dx:.2f} × {p.dy:.2f} × {p.dz:.2f} m<br>"
            f"Volume: {p.volume:.3f} m³ | Weight: {p.weight:.1f} kg<br>"
            f"Orientation: #{p.orientation_index}"
        )

        show_legend = p.package_id not in seen_legend_pkgs
        seen_legend_pkgs.add(p.package_id)

        fig.add_trace(
            go.Mesh3d(
                x=vx,
                y=vy,
                z=vz,
                i=_BOX_I,
                j=_BOX_J,
                k=_BOX_K,
                color=p.color,
                opacity=0.92,
                flatshading=True,
                lighting=dict(ambient=0.65, diffuse=0.8, specular=0.25, roughness=0.5),
                name=p.package_id,
                legendgroup=p.package_id,
                showlegend=show_legend,
                text=[hover_text] * 8,
                hoverinfo="text",
            )
        )

        bx, by, bz = _box_wireframe_coords(p.x, p.y, p.z, p.dx, p.dy, p.dz)
        edge_x.extend(bx)
        edge_y.extend(by)
        edge_z.extend(bz)

    if edge_x:
        fig.add_trace(
            go.Scatter3d(
                x=edge_x,
                y=edge_y,
                z=edge_z,
                mode="lines",
                line=dict(color="#0F172A", width=1.5),
                showlegend=False,
                hoverinfo="skip",
            )
        )

    fig.update_layout(
        title=dict(text=title, x=0.02, font=dict(size=16, color="#0F172A")),
        height=600,
        margin=dict(l=10, r=10, t=45, b=10),
        paper_bgcolor="#FFFFFF",
        legend=dict(
            orientation="v",
            yanchor="top",
            y=0.98,
            xanchor="left",
            x=0.01,
            bgcolor="rgba(255,255,255,0.85)",
            bordercolor="#E2E8F0",
            borderwidth=1,
        ),
        scene=dict(
            xaxis=dict(
                title="Length X (m)",
                range=[0, container.length],
                backgroundcolor="#F8FAFC",
                gridcolor="#CBD5E1",
                showbackground=True,
            ),
            yaxis=dict(
                title="Width Y (m)",
                range=[0, container.width],
                backgroundcolor="#F8FAFC",
                gridcolor="#CBD5E1",
                showbackground=True,
            ),
            zaxis=dict(
                title="Height Z (m)",
                range=[0, container.height],
                backgroundcolor="#F1F5F9",
                gridcolor="#CBD5E1",
                showbackground=True,
            ),
            aspectmode="data",
            camera=dict(eye=dict(x=1.55, y=-1.65, z=1.15)),
        ),
    )

    return fig
