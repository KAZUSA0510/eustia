"""Validate the actual output contract and bind scientific values to saved computations."""
import json
from pathlib import Path
import tempfile
from sources import local, pointer, read_json, dump, digest, require


def same(a,b):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a,(int,float)) and isinstance(b,(int,float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a)==len(b) and all(same(i,j) for i,j in zip(a,b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys()==b.keys() and all(same(a[k],b[k]) for k in a)
    return type(a) is type(b) and a==b


def value(out, ref):
    path, _, ptr = ref.partition("#")
    require(path.endswith(".json") and path not in ("result.json","bindings.json"), "use a JSON evidence path")
    return pointer(read_json(local(out,path)),ptr)


def publish(out, result, links):
    """Verify source bindings before writing. Use exact values, round only the visible narrative."""
    out=Path(out).resolve()
    require(isinstance(result,dict) and "case_id" in result,"need case_id in a result object")
    for path, ref in links.items():
        require(same(pointer(result,path),value(out,ref)), f"binding mismatch: {path} vs {ref}")
    dump(out/"bindings.json",links)
    dump(out/"result.json",result)


def names(items):
    if isinstance(items, dict):
        return list(items)
    if isinstance(items,str):
        return [items]
    if not isinstance(items,list):
        return []
    result=[]
    for entry in items:
        if isinstance(entry,str):
            result.append(entry)
        elif isinstance(entry,dict):
            for k in ["name","field","key","id"]:
                if k in entry and isinstance(entry[k],str):
                    result.append(entry[k])
                    break
    return result


def shape(spec, obj, path, errors, notes):
    if isinstance(spec,list):
        spec={"required":names(spec)}
    if not isinstance(spec,dict):
        notes.append(f"{path}: review narrative contract")
        return
    kind=spec.get("type")
    kinds={"string":str, "object":dict, "array":list,"boolean":bool,"number":(float,int),
           "integer":int,"null":type(None)}
    if isinstance(kind,str) and kind in kinds:
        if not isinstance(obj,kinds[kind]) or (isinstance(obj,bool) and kind in ("number","integer")):
            errors.append(f"{path}: expected {kind}")
            return
    if "enum" in spec and not any(same(obj,v) for v in spec["enum"]):
        errors.append(f"{path}: value not in enum")
    if isinstance(obj,list):
        if len(obj)<spec.get("minItems",0):
            errors.append(f"{path}: too few items")
        if isinstance(spec.get("items"),dict):
            for i, entry in enumerate(obj):
                shape(spec["items"],entry,f"{path}/{i}",errors,notes)
    if not isinstance(obj,dict):
        return
    for key in ["schema","json_schema","result_schema","result.json","result_json"]:
        if isinstance(spec.get(key),dict) and key not in obj:
            shape(spec[key],obj,path,errors,notes)
            return
    required=[]
    for key in ["required","required_fields","fields","required_keys","output_fields"]:
        required.extend(names(spec.get(key)))
    props=spec.get("properties",{})
    if not isinstance(props,dict):
        props={}
    if not required and not props and not kind:
        ignore={"description","format","notes","example","constraints","filename","path","artifacts",
                "required_files","files","instructions","version","schema_version","$schema"}
        required=[k for k in spec if k not in ignore]
        props={k:v for k,v in spec.items() if isinstance(v,dict) and k in required}
        notes.append(f"{path}: flat contract, verify inferred keys {required}")
    if not required and props:
        notes.append(f"{path}: review optional properties {list(props)}")
    for k in sorted(set(required)):
        if k not in obj:
            errors.append(f"missing {path}/{k}")
        elif obj[k] is None or obj[k]=="" or obj[k]==[] or obj[k]=={}:
            notes.append(f"{path}/{k}: justify empty value or mark partial")
    if spec.get("additionalProperties") is False:
        for k in obj.keys()-props.keys():
            errors.append(f"{path}: extra field {k}")
    for k,v in props.items():
        if k in obj and isinstance(v,dict):
            shape(v,obj[k],f"{path}/{k}",errors,notes)


def check_references(obj, out, errors, field="", location="$"):
    if isinstance(obj,dict):
        for key,part in obj.items():
            check_references(part,out,errors,key.lower(),f"{location}/{key}")
    elif isinstance(obj,list):
        for i,part in enumerate(obj):
            check_references(part,out,errors,field,f"{location}/{i}")
    elif isinstance(obj,str) and len(obj)<320 and "\n" not in obj and "://" not in obj:
        if field not in {"chart","figure","figures","plot","report","artifacts","output_files",
                         "clean_file","cleaned_file","evidence_files","preview","script"} and not (
            field.endswith(("_path","_file")) and field.startswith(("output","figure","plot","report","chart","clean","result"))):
            return
        name=obj.split("#",1)[0]
        if Path(name).suffix.lower() in {".png",".svg",".jpg",".pdf",".csv",".tsv",".json",".jsonl",
                                         ".py",".sql",".xlsx",".docx",".pptx",".md",".txt",".html"}:
            try:
                require(local(out,name).stat().st_size>0,"empty file")
            except Exception as e:
                errors.append(f"{location}: missing or empty output {name}: {e}")


def check(root,out,replay=False):
    errors,notes=[],[]
    dest=out/"audit"
    case=read_json(root/"case.json") if (root/"case.json").exists() else {}
    result=read_json(out/"result.json")
    require(isinstance(result,dict), "expected JSON object")
    if result.get("_flow_draft"):
        errors.append("draft result: map actual output_contract and review issues")
    if "case_id" not in result or ("case_id" in case and not same(case["case_id"],result.get("case_id"))):
        errors.append("wrong or missing case_id")
    spec=case.get("output_contract")
    if spec:
        shape(spec,result,"$",errors,notes)
        try:
            import jsonschema
            if isinstance(spec,dict) and spec.get("type")=="object" and "properties" in spec and "$ref" not in json.dumps(spec):
                jsonschema.validate(result,spec)
        except ImportError:
            notes.append("basic contract checks only, review additional schema rules")
        except Exception as e:
            errors.append(f"schema: {str(e)[:400]}")
    else:
        notes.append("check task.md for required fields and files")
    check_references(result,out,errors)
    if isinstance(spec,dict) and "required_files" in spec:
        check_references(spec["required_files"],out,errors,"output_files","contract")
    if (out/"bindings.json").is_file():
        links=read_json(out/"bindings.json")
        if not links:
            notes.append("no result bindings, check manually")
        for path, ref in links.items():
            try:
                if not same(pointer(result,path),value(out,ref)):
                    errors.append(f"number or structure drift: {path} vs {ref}")
            except Exception as e:
                errors.append(f"{path}: {e}")
    else:
        notes.append("no bindings.json, manually verify all result values")
    for p in out.iterdir():
        if p.name.startswith((".compute-", ".previous-")):
            errors.append(f"move obsolete checkpoint {p.name} out of deliverables")
    if not dest.is_dir():
        errors.append("missing audit directory")
        return errors,notes
    try:
        manifest=read_json(dest/"manifest.json")
        require(isinstance(manifest,dict) and {"run.json","stats.json","summary.json","report.md",
                "quality.json","recipe.json","clean.json","raw.json"} <= manifest.keys(),"incomplete manifest")
    except Exception as e:
        return errors+[f"manifest: {e}"],notes
    for rel,sha in manifest.items():
        try:
            if digest(local(dest,rel))!=sha:
                errors.append("artifact changed: "+rel)
        except Exception as e:
            errors.append("missing artifact: "+str(e))
    try:
        log=read_json(dest/"run.json")
        require(isinstance(log,dict) and "case_id" in log and isinstance(log.get("inputs"),dict)
                and isinstance(log.get("issues"),list),"invalid run log")
    except Exception as e:
        return errors+[f"run.json: {e}"],notes
    if not same(log["case_id"],result.get("case_id")):
        errors.append("audit and result case mismatch")
    for name,sha in log["inputs"].items():
        try:
            if digest(local(root,name))!=sha:
                errors.append("input changed: "+name)
        except Exception as e:
            errors.append("source: "+str(e))
    if log["issues"]:
        notes.append({"unresolved":log["issues"]})
        if str(result.get("status","")).lower() in {"success","ok","completed","complete","done"}:
            errors.append("success with unresolved pipeline issues: review status")
    if replay:
        from flow import pipeline
        with tempfile.TemporaryDirectory() as td:
            other=Path(td)/"audit"
            pipeline(root,read_json(dest/"recipe.json"),other,replay=True)
            for rel in read_json(other/"manifest.json"):
                if rel in {"run.json","figure.png"} or rel.startswith(("snapshot/","code/")):
                    continue
                if not (dest/rel).exists():
                    errors.append("replay missing: "+rel)
                    continue
                if rel.endswith(".json"):
                    equal=same(read_json(dest/rel),read_json(other/rel))
                else:
                    equal=(dest/rel).read_text(encoding="utf-8")== (other/rel).read_text(encoding="utf-8")
                if not equal:
                    errors.append("replay disagrees: "+rel)
    notes.append("inspect the rendered figure, task-specific evidence, status and unbound statements")
    return errors,notes
