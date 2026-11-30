# assets/*.webp → ui/css/05_assets.css (base64 data-URI, CSS ভ্যারিয়েবল --art-<নাম>)
import base64, glob, os
out = ["/* স্বয়ংক্রিয়: python3 gen_assets.py */", ":root{"]
for f in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "*.webp"))):
    n = os.path.basename(f)[:-5]
    out.append("--art-%s:url(data:image/webp;base64,%s);" % (n, base64.b64encode(open(f, "rb").read()).decode()))
out.append("}")
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "css", "05_assets.css"), "w").write("\n".join(out) + "\n")
print("ok")
