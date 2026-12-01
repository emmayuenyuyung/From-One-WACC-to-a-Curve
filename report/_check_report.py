import pymupdf

d = pymupdf.open("report.pdf")
t = "".join(p.get_text() for p in d)
for bad in ("@@", "None", "nan", "??"):
    print(bad, bad in t)
print("pages", d.page_count)
print("--- page 1")
print(d[0].get_text()[:600])
print("--- page 6 tail")
print(d[-1].get_text()[-500:])