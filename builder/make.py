"""বিল্ড: src_py/*.py (সাজানো ক্রমে) + ui/ (index.html + css/*.css + js/*.js) → algo_builder.py (একক ফাইল; Termux-এ শুধু এটাই চালান)
সম্পাদনা করুন শুধু src_py/ আর ui/-এর ছোট ফাইলগুলো; algo_builder.py ও *.tpl.py জেনারেটেড।  ফাইল-মানচিত্র: ARCHITECTURE.md"""
import glob, os
H = os.path.dirname(os.path.abspath(__file__))
rd = lambda p: open(p, encoding="utf-8").read()
parts = sorted(glob.glob(os.path.join(H, "src_py", "*.py")))
tpl = "".join(rd(p) for p in parts)
open(os.path.join(H, "algo_builder.tpl.py"), "w", encoding="utf-8").write(tpl)
import base64
assets = "".join(":root{--img-%s:url(data:image/webp;base64,%s)}\n" % (os.path.splitext(os.path.basename(p))[0], base64.b64encode(open(p, "rb").read()).decode()) for p in sorted(glob.glob(os.path.join(H, "ui", "assets", "*.webp"))))
css = assets + "".join(rd(p) for p in sorted(glob.glob(os.path.join(H, "ui", "css", "*.css"))))
js = "".join(rd(p) for p in sorted(glob.glob(os.path.join(H, "ui", "js", "*.js"))))
html = rd(os.path.join(H, "ui", "index.html")).replace("@@CSS@@\n", css, 1).replace("@@JS@@\n", js, 1)
open(os.path.join(H, "ui.html"), "w", encoding="utf-8").write(html)      # তুলনার জন্য জেনারেটেড একত্র UI
assert "'''" not in html, "HTML-এ ''' আছে"
assert not html.rstrip().endswith("\\")
out = tpl.replace("@@HTML@@", html)
assert "@@HTML@@" not in out
open(os.path.join(H, "algo_builder.py"), "w", encoding="utf-8").write(out)
print("built", len(out), "from", len(parts), "py modules +", len(glob.glob(os.path.join(H, "ui", "js", "*.js"))), "js +", len(glob.glob(os.path.join(H, "ui", "css", "*.css"))), "css")
