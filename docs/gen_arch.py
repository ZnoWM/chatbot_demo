import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import os

OUT = os.path.join(os.path.dirname(__file__), 'images', 'architecture.png')

fig, ax = plt.subplots(figsize=(13, 6))
ax.set_xlim(0, 13)
ax.set_ylim(0, 6)
ax.axis('off')
fig.patch.set_facecolor('#FFFFFF')
ax.set_facecolor('#FFFFFF')


def rbox(x, y, w, h, fc, ec, lw=2):
    ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle='round,pad=0.12',
        facecolor=fc, edgecolor=ec, linewidth=lw, zorder=2,
    ))


def t(x, y, s, size=9, color='#1F2937', bold=False, ha='center', va='center'):
    ax.text(x, y, s, ha=ha, va=va, fontsize=size,
            fontweight='bold' if bold else 'normal', color=color, zorder=3)


def arrow(x1, y1, x2, y2, color, bi=False):
    style = '<|-|>' if bi else '-|>'
    ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle=style, color=color,
                                lw=1.6, mutation_scale=16), zorder=4)


# ── outer dashed border ─────────────────────────────────────────────────────
ax.add_patch(FancyBboxPatch(
    (0.1, 0.12), 12.8, 5.76, boxstyle='round,pad=0.1',
    facecolor='none', edgecolor='#D1D5DB', linewidth=1,
    linestyle='dashed', zorder=1,
))
t(1.1, 5.72, 'Databricks App', size=8, color='#9CA3AF')

# ── app.py ──────────────────────────────────────────────────────────────────
rbox(0.3, 1.8, 2.5, 3.5, '#EFF6FF', '#3B82F6')
t(1.55, 5.03, 'app.py', size=11.5, bold=True, color='#1D4ED8')
t(1.55, 4.65, 'Streamlit UI', size=8.5, color='#6B7280')
for i, s in enumerate(['chat_message()', 'st.dataframe', 'st.*_chart', 'Mermaid SVG', 'Context bar']):
    t(0.5, 4.2 - i * 0.44, f'• {s}', size=8.2, ha='left')

# ── logic.py ─────────────────────────────────────────────────────────────────
rbox(3.8, 1.8, 3.8, 3.5, '#FFF7ED', '#F97316')
t(5.7, 5.03, 'logic.py', size=11.5, bold=True, color='#C2410C')
t(5.7, 4.65, 'Agentic Loop', size=8.5, color='#6B7280')
for i, s in enumerate(['run_agentic_loop()', 'while True: _predict()', 'tool_calls dispatch', 'run_task  →  subagent', 'trim_context()']):
    t(3.95, 4.2 - i * 0.44, f'• {s}', size=8.2, ha='left')

# ── tools.py ─────────────────────────────────────────────────────────────────
rbox(8.65, 1.8, 4.1, 3.5, '#ECFDF5', '#10B981')
t(10.7, 5.03, 'tools.py', size=11.5, bold=True, color='#065F46')
t(10.7, 4.65, 'execute_tool()', size=8.5, color='#6B7280')
for i, s in enumerate(['list_warehouses', 'show_catalogs / schemas / tables', 'describe_table / select_data', 'run_query / search_tables', 'display_table / plot_chart']):
    t(8.8, 4.2 - i * 0.44, f'• {s}', size=8.2, ha='left')

# ── LLM ──────────────────────────────────────────────────────────────────────
rbox(3.8, 0.22, 3.8, 1.35, '#FEE2E2', '#E8471C')
t(5.7, 1.2, 'Meta Llama 3.3 70B', size=10, bold=True, color='#991B1B')
t(5.7, 0.84, 'Databricks Foundation Model API', size=8, color='#374151')
t(5.7, 0.49, 'mlflow.deployments  •  auto workspace auth', size=7.5, color='#6B7280')

# ── Databricks Workspace ──────────────────────────────────────────────────────
rbox(8.65, 0.22, 4.1, 1.35, '#EDE9FE', '#7C3AED')
t(10.7, 1.2, 'Databricks Workspace', size=10, bold=True, color='#4C1D95')
t(10.7, 0.84, 'SQL Warehouse  •  Unity Catalog', size=8, color='#374151')
t(10.7, 0.49, 'Statement Execution API  •  SDK', size=7.5, color='#6B7280')

# ── arrows ────────────────────────────────────────────────────────────────────
arrow(2.8, 3.55, 3.8, 3.55, '#3B82F6', bi=True)
t(3.3, 3.78, 'messages\n+ events', size=7.2, color='#3B82F6')

arrow(7.6, 3.55, 8.65, 3.55, '#10B981', bi=True)
t(8.12, 3.78, 'tool\ncalls', size=7.2, color='#10B981')

arrow(5.7, 1.8, 5.7, 1.57, '#E8471C', bi=True)

arrow(10.7, 1.8, 10.7, 1.57, '#7C3AED', bi=True)

plt.tight_layout(pad=0.2)
plt.savefig(OUT, dpi=150, bbox_inches='tight', facecolor='#FFFFFF', edgecolor='none')
print(f'Saved → {OUT}')
