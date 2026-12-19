"""Run the same controlled input through two local engines separately. Uses openpyxl for fixtures only."""
import argparse, os, sys, json, shutil, tempfile
from pathlib import Path
from openpyxl import Workbook

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--engine", type=Path, default=HERE.parent)
ap.add_argument("--report", type=Path)
args = ap.parse_args()
sys.path.insert(0, str(args.engine.resolve() / "scripts"))
from deck import load, sha
from evidence import bindings, assess

def probe(name):
    p = load("plan.json")
    a = p["bindings"]["prior"]
    b = p["bindings"]["current"]
    page = p["pages"][1]
    if name.startswith("xlsx"):
        for group, row, ref, expected in [("Old", 2, a, "30"), ("New", 3, b, "24")]:
            ref.clear()
            ref.update(source="measure.xlsx", page=1, cell=[row, 2], locator=f"B{row}")
            if name == "xlsx shifted":
                ref["cell"][0] += 1
                ref["value"] = expected
            elif name == "xlsx labels" or name == "xlsx wrong group":
                ref.update(group=group, header="Time (s)", unit="s", value=expected)
            elif name == "xlsx wrong header":
                ref.update(header="Time (ms)", header_row=1)
        if name == "xlsx wrong group":
            a["group"] = "New"
    if name == "signed":
        p["pages"] = [dict(role="comparison",seconds=30,claim="A is lower by {{gap}} °C",
                            items=[dict(role="title",idx=0,text="A is lower by {{gap}} °C")],
                            notes="A reads {{a}} °C and B reads {{b}} °C.",
                            evidence=[dict(source="signs.txt",locator="sensor",quote="A −3 °C. B 2 °C.")],
                            comparison=dict(left="a",right="b",relation="<",difference="gap"),
                            uncertainty="One reading per sensor.")]
        p["expected_count"]=1
        p["bindings"]={k:dict(source="signs.txt",locator="sensor",quote="A −3 °C. B 2 °C.",
                               value=v,group=k.upper(),unit="°C") for k,v in [("a","−3"),("b","2")]}
        p["bindings"]["gap"]=dict(op="-",args=["b","a"])
    if name == "zero seconds": page["seconds"] = 0
    if name == "negative seconds": page["seconds"] = -1
    if name == "missing role": page.pop("role")
    if name == "missing uncertainty": page.pop("uncertainty")
    if name == "missing locator": page["evidence"][1].pop("locator")
    if name == "stray number in uncertainty": page["uncertainty"] = "Only 17 paired runs."
    if name == "bad panel": page["evidence"][0]["quote"] = "Table 11. Old 30 s. New 24 s."
    if name == "same units": a["unit"]=b["unit"]="s"
    if name == "wrong chart category":
        page["items"][1] = dict(role="chart", idx=1,
            series=[[["Old","{{current}}"],["New","{{prior}}"]]])
    if name == "valid chart":
        page["items"][1] = dict(role="chart", idx=1,
            series=[[["Old","{{prior}}"],["New","{{current}}"]]])
    if name == "source missing": page["evidence"][1]["source"]="other.txt"
    if name == "unsupported chart number":
        page["items"][1] = dict(role="chart", idx=1, series=[[["Old",30],["New",42]]])
    if name == "unit inside larger number":
        b.update(quote="New 24 s.",value="4")
    if name == "unsupported decimal": page["notes"] += " Reported precision 0.087."
    if name == "no group letter collision":
        a.update(source="groups.txt",quote="A 30 s. AB 24 s.",group="A",display_group="Old")
    if name == "wrong direction in notes":
        page["notes"] += " The new run took {{saving}} s more."
    if name == "blank quote":
        page["evidence"][1]["quote"]="   "
    if name == "sparse cell":
        a.update(source="measure.xlsx",page=1,cell=[4,2])
        a.pop("value");a.pop("group");a.pop("header");a.pop("unit")
    if name == "edited original referenced":
        p["edits"]=[dict(page=2,id=2,old="prior",new="{{prior}} s",reason="align")]
    bindings(p,{})
    report=assess(p)
    return report["flags"]+[f for row in report["pages"] for f in row["flags"]]

controls=["unchanged","same units","xlsx labels","signed","valid chart",
          "no group letter collision","edited original referenced"]
faults=["xlsx shifted","xlsx wrong group","xlsx wrong header","sparse cell","zero seconds",
        "negative seconds","missing role","missing uncertainty","missing locator","stray number in uncertainty",
        "bad panel","wrong chart category","source missing","unsupported chart number","unit inside larger number",
        "unsupported decimal","wrong direction in notes","blank quote"]
cwd=Path.cwd()
observations=[]
with tempfile.TemporaryDirectory() as root:
    try:
        os.chdir(root)
        for filename in ("plan.json","source.txt"):
            shutil.copyfile(HERE/filename,filename)
        Path("signs.txt").write_text("A −3 °C. B 2 °C.",encoding="utf8")
        Path("groups.txt").write_text("A 30 s. AB 24 s.",encoding="utf8")
        book=Workbook()
        sheet=book.active
        for row in [["Group","Time (s)"],["Old",30],["New",24],["Empty",None],["Other",48]]:
            sheet.append(row)
        book.save("measure.xlsx")
        for case in controls+faults:
            try: flags=probe(case)
            except (ValueError,ArithmeticError,KeyError) as e: flags=[type(e).__name__+" "+str(e)]
            observations.append(dict(name=case, expected=case in faults, flags=flags,
                                     correct=bool(flags)==(case in faults)))
    finally: os.chdir(cwd)
report=dict(faults=len(faults),detected=sum(x["expected"] and x["correct"] for x in observations),
            controls=len(controls),false_alarms=sum(not x["expected"] and not x["correct"] for x in observations),
            plan_sha256=sha((HERE/"plan.json").read_bytes()),tests=observations)
print({k:v for k,v in report.items() if k!="tests"})
for row in observations:
    if not row["correct"]: print(row["name"],row["flags"])
if args.report: args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if any(not x["correct"] for x in observations): sys.exit(1)
