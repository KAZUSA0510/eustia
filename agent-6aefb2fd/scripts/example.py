"""Synthetic example and paired, local ablation. No network or external data."""
import csv
import json
from pathlib import Path
import sqlite3
from contextlib import closing
import sys
import tempfile

from sources import dump, read_json, require, read_source
from prepare import compare
from flow import run
from deliver import publish, check

HEADER = ["sample","batch","load_g"]
ROWS = [("01","A",2),("02","A",4),("03","A",6),("04","A",8),("05","A",80),
        ("06","B",3),("07","B",5),("08","B",7),("09","B",9),("09","B",9),("10","B","ND")]


def make_db(p, records):
    with closing(sqlite3.connect(p)) as db:
        db.execute("CREATE TABLE balance (code TEXT, lot TEXT, grams)")
        db.executemany("INSERT INTO balance VALUES (?,?,?)",records)
        db.commit()


def demo(base):
    root,out=base/"input",base/"output"
    root.mkdir(parents=True)
    with (root/"weigh.csv").open("w",encoding="utf-8",newline="") as f:
        csv.writer(f).writerows([HEADER,*ROWS])
    make_db(root/"balance.db",ROWS[::-1])
    dump(root/"case.json",dict(case_id="demo",output_contract=dict(
        required=["case_id","status","retained","statistics","evidence","limits","changes","chart"])))
    (root/"task.md").write_text("Synthetic weighing log. sample=text ID, batch=group, load_g=grams. "
      "ND missing. Remove only identical imported records. Compare batch summaries and check raw DB.",encoding="utf-8")
    p=dict(source=dict(path="weigh.csv"), fields=dict(sample=dict(type="id"),batch=dict(type="category"),
           load_g=dict(type="number",unit="g",missing=["ND"],min=0)),by=["batch"],key=["sample"],
           dedup="exact",required=["sample","batch"],metrics=["load_g"],outliers="group",
           rationale="按模拟称量表的组别汇总，重复导入只计一次。缺测保留为空。",
           compare=[dict(source=dict(path="balance.db",table="balance"),
                         columns=dict(sample="code",batch="lot",load_g="grams"))],
           queries=[dict(path="balance.db",name="原始分组数",
                         sql="SELECT lot, count(*) AS n FROM balance GROUP BY lot ORDER BY lot"),
                    dict(path="@clean",name="清洗后分组均值",
                         sql="SELECT batch, COUNT(load_g) AS n, AVG(load_g) AS avg_g FROM clean GROUP BY batch ORDER BY batch")])
    dump(base/"plan.json",p)
    require(run(root,out,base/"plan.json")==0,"demo run failed")
    a=read_json(out/"audit/summary.json")
    require([s["n"] for s in a["stats"]]==[9,5,4],"denominators")
    require([s["mean"] for s in a["stats"][1:]]==[20,6],"group means")
    require(a["stats"][1]["flagged"]==1 and a["stats"][1]["mean_without_flags"]==5,"sensitivity")
    require(a["comparisons"][0]["matched"]==11,"raw agreement")
    result=dict(case_id=a["case_id"],status="complete",retained=a["quality"]["retained"],
                statistics=a["stats"],evidence=["audit/members.json","audit/queries.json","audit/report.md"],
                limits=a["uncertainty"],changes="audit/events.json",chart="audit/figure.svg")
    publish(out,result,{"/retained":"audit/summary.json#/quality/retained",
                        "/statistics":"audit/stats.json","/limits":"audit/summary.json#/uncertainty"})
    errors,_=check(root,out,True)
    require(not errors,str(errors))
    print("Synthetic example passed, including deterministic replay.")
    return root,p


def ablation(root,p):
    """Both methods see the same raw table and SQLite projection, in the same order."""
    cases=[("identical",ROWS,False),("reordered",ROWS[::-1],False),
           ("numeric_text",[(a,b,str(v)+".0" if isinstance(v,int) else v) for a,b,v in ROWS],False),
           ("loss",ROWS[:-1],True),("extra",ROWS+ROWS[:1],True),
           ("balanced_swap",[("01","A",4),("02","A",2)]+ROWS[2:],True),
           ("shift",[(a,b,v+1 if type(v)==int else v) for a,b,v in ROWS],True),
           ("group",[("01","B",2)]+ROWS[1:],True),
           ("key",[("1","A",2)]+ROWS[1:],True),
           ("multiplicity",ROWS[:9]+[ROWS[1],ROWS[10]],True),
           ("bad_code",ROWS[:-1]+[("10","B","?")],True),
           ("null",ROWS[:-1]+[("10","B",None)],True)]
    raw,_=read_source(root,p["source"])
    output=[]
    for name, records, fault in cases:
        db=name+".sqlite"
        make_db(root/db,records)
        cfg=dict(p["compare"][0],source=dict(path=db,table="balance"))
        other,_=read_source(root,cfg["source"])
        basic=len(other)!=len(raw)
        full=compare(root,cfg,raw,p)["status"]=="mismatch"
        output.append(dict(test=name,fault=fault,count_only=basic,multiset=full))
        require(full==fault,name)
    print(json.dumps(output,ensure_ascii=False,indent=2))
    print("TP, FP", {key:(sum(i[key] and i["fault"] for i in output),
                         sum(i[key] and not i["fault"] for i in output)) for key in ["count_only","multiset"]})


if __name__=="__main__":
    if len(sys.argv)>1:
        base=Path(sys.argv[1]).resolve()
        require(not base.exists(),"choose a new example folder")
        demo(base)
    else:
        with tempfile.TemporaryDirectory() as td:
            root,p=demo(Path(td))
            ablation(root,p)
