"""Execute notebooks in-process and store the real outputs in the .ipynb files.

A minimal substitute for `jupyter nbconvert --execute` for machines without Jupyter.
Usage:  python pipeline/run_notebooks.py [notebook.ipynb ...]
"""
import ast, base64, contextlib, io, json, os, sys, time, traceback
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

NB_DIR = Path(__file__).resolve().parents[2] / "docs" / "notebooks"


def run(path):
    nb = json.loads(path.read_text())
    outputs, buf, count = [], io.StringIO(), 0

    def flush():
        if buf.getvalue():
            outputs.append({"output_type": "stream", "name": "stdout", "text": buf.getvalue()})
            buf.seek(0); buf.truncate()

    def rich(obj):
        data = {"text/plain": repr(obj)}
        if hasattr(obj, "_repr_html_"):
            data["text/html"] = obj._repr_html_()
        return data

    def display(*objs):
        flush()
        outputs.extend({"output_type": "display_data", "data": rich(o), "metadata": {}} for o in objs)

    def show(*a, **k):
        flush()
        for n in plt.get_fignums():
            png = io.BytesIO(); plt.figure(n).savefig(png, format="png", dpi=90, bbox_inches="tight")
            outputs.append({"output_type": "display_data", "metadata": {},
                            "data": {"image/png": base64.b64encode(png.getvalue()).decode(), "text/plain": "<Figure>"}})
        plt.close("all")

    plt.show = show
    ns = {"__name__": "__main__", "display": display}
    os.chdir(path.parent)
    for cell in nb["cells"]:
        if cell["cell_type"] != "code":
            continue
        outputs = []; count += 1
        tree = ast.parse("".join(cell["source"]))
        last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
        with contextlib.redirect_stdout(buf):
            exec(compile(tree, path.name, "exec"), ns)
            value = eval(compile(ast.Expression(last.value), path.name, "eval"), ns) if last else None
        flush()
        if plt.get_fignums():
            show()
        if value is not None and not "".join(cell["source"]).rstrip().endswith(";"):
            outputs.append({"output_type": "execute_result", "execution_count": count,
                            "data": rich(value), "metadata": {}})
        cell["outputs"], cell["execution_count"] = outputs, count
    path.write_text(json.dumps(nb, indent=1))


if __name__ == "__main__":
    targets = [Path(a).resolve() for a in sys.argv[1:]] or sorted(NB_DIR.glob("*.ipynb"))
    for p in targets:
        t = time.time()
        try:
            run(p)
        except Exception:
            traceback.print_exc(); sys.exit(f"FAILED: {p.name}")
        print(f"OK  {p.name}  ({time.time() - t:.0f}s)", flush=True)
