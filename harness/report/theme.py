from __future__ import annotations


COLORS = {
    "ink": "#17202a",
    "muted": "#536273",
    "subtle": "#6a7787",
    "bg": "#f4f6f8",
    "surface": "#ffffff",
    "surface_alt": "#eef2f5",
    "border": "#d7dee7",
    "border_subtle": "#e6ebf0",
    "primary": "#2563eb",
    "primary_dark": "#1d4ed8",
    "secondary": "#0f766e",
    "warning": "#b45309",
    "danger": "#c2410c",
    "neutral_bar": "#5f6f82",
    "variance": "#8a5a44",
}

CHART_PALETTE = ["#2563eb", "#0f766e", "#7c3aed", "#b45309", "#c2410c", "#5f6f82"]


def streamlit_css() -> str:
    return """
    <style>
    :root {
      --eval-ink: oklch(0.22 0.025 252);
      --eval-muted: oklch(0.45 0.032 250);
      --eval-bg: oklch(0.965 0.008 248);
      --eval-surface: oklch(1 0 0);
      --eval-surface-alt: oklch(0.94 0.012 248);
      --eval-border: oklch(0.86 0.018 248);
      --eval-primary: oklch(0.54 0.19 260);
      --eval-primary-soft: oklch(0.95 0.035 260);
      --eval-success-soft: oklch(0.95 0.04 175);
      --eval-warning-soft: oklch(0.95 0.05 75);
      --eval-danger-soft: oklch(0.95 0.05 35);
      --eval-radius: 8px;
    }
    .stApp {
      background: var(--eval-bg);
      color: var(--eval-ink);
    }
    .block-container {
      padding-top: 1.4rem;
      padding-bottom: 3rem;
      max-width: 1500px;
    }
    h1, h2, h3 {
      color: var(--eval-ink);
      letter-spacing: 0;
      text-wrap: balance;
    }
    h1 {
      font-size: 1.75rem;
      line-height: 1.2;
      margin-bottom: 0.25rem;
    }
    h2 {
      font-size: 1.25rem;
      margin-top: 1.25rem;
    }
    h3 {
      font-size: 1.05rem;
    }
    p, li, label, .stCaptionContainer {
      color: var(--eval-muted);
    }
    [data-testid="stMetric"] {
      background: var(--eval-surface);
      border: 1px solid var(--eval-border);
      border-radius: var(--eval-radius);
      padding: 0.85rem 0.95rem;
    }
    [data-testid="stMetricValue"] {
      font-size: 1.45rem;
      color: var(--eval-ink);
    }
    [data-testid="stMetricLabel"] {
      color: var(--eval-muted);
    }
    div[data-testid="stDataFrame"] {
      border: 1px solid var(--eval-border);
      border-radius: var(--eval-radius);
      overflow: hidden;
      background: var(--eval-surface);
    }
    .stButton > button,
    .stDownloadButton > button {
      border-radius: 7px;
      border: 1px solid var(--eval-border);
      min-height: 2.35rem;
      font-weight: 600;
    }
    .stButton > button[kind="primary"] {
      background: var(--eval-primary);
      border-color: var(--eval-primary);
      color: white;
    }
    .stTextInput input,
    .stNumberInput input,
    .stSelectbox [data-baseweb="select"],
    .stMultiSelect [data-baseweb="select"] {
      border-radius: 7px;
    }
    code, pre {
      font-size: 0.86rem;
      border-radius: 7px;
    }
    a {
      color: var(--eval-primary);
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after {
        animation-duration: 0.001ms !important;
        transition-duration: 0.001ms !important;
        scroll-behavior: auto !important;
      }
    }
    </style>
    """


def static_report_css() -> str:
    return f"""
    :root {{
      --ink: oklch(0.22 0.025 252);
      --muted: oklch(0.45 0.032 250);
      --subtle: oklch(0.53 0.03 250);
      --bg: oklch(0.965 0.008 248);
      --surface: oklch(1 0 0);
      --surface-alt: oklch(0.94 0.012 248);
      --border: oklch(0.86 0.018 248);
      --border-subtle: oklch(0.91 0.014 248);
      --primary: oklch(0.54 0.19 260);
      --radius: 8px;
    }}
    body{{margin:0;font:14px system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}}
    header{{padding:24px 32px;background:var(--ink);color:white;border-bottom:4px solid var(--primary)}}
    main{{padding:24px 32px;display:grid;gap:20px;max-width:1500px;margin:0 auto}}
    h1,h2,h3{{margin:0 0 12px;letter-spacing:0;text-wrap:balance}}
    h1{{font-size:28px;line-height:1.18}}
    h2{{font-size:19px;line-height:1.25}}
    h3{{font-size:15px;line-height:1.3}}
    section{{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:18px;overflow:auto}}
    table{{border-collapse:collapse;width:100%;font-size:13px}}
    th,td{{border-bottom:1px solid var(--border-subtle);padding:8px;text-align:left;vertical-align:top}}
    th{{color:var(--muted);font-weight:650;background:var(--surface-alt)}}
    tr:last-child td{{border-bottom:0}}
    a{{color:var(--primary);font-weight:600;text-decoration:none}}
    a:hover{{text-decoration:underline}}
    .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}}
    .chart{{width:100%;max-height:420px;object-fit:contain;border:1px solid var(--border-subtle);border-radius:6px;background:var(--surface)}}
    .shot{{width:100%;border:1px solid var(--border);border-radius:6px;background:var(--surface-alt)}}
    .mono{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}}
    .muted{{color:var(--muted)}}
    """


def svg_style() -> str:
    return (
        f"<style>text{{font-family:system-ui,-apple-system,Segoe UI,sans-serif;fill:{COLORS['ink']}}}"
        f".axis{{stroke:{COLORS['subtle']};stroke-width:1}}"
        f".grid{{stroke:{COLORS['border_subtle']};stroke-width:1}}"
        ".label{font-size:12px}.title{font-size:16px;font-weight:700}</style>"
    )
