"""Resume mentor-roster comment collection with ten visible comments per post."""
import argparse
import hashlib
import json
import pathlib
import re
import time
import urllib.error
import comment_agent_loop as core

ROOT=pathlib.Path(__file__).resolve().parent
ASKING=re.compile("导师|评价|避雷|读研|研究生|怎么样|怎么啊|求助|推荐|课题组")
PUBLICITY=re.compile(r"论文|刊物|新闻|招聘|招生|讲座|Nature|JACS|Angew|Nat\.|学术大咖|教师代表发言",re.I)
REVIEW_SIGNAL=re.compile("评价|避雷|读研|研究生生活|怎么样|怎么啊|带学生|延毕|毕业要求|相处|组内经历|氛围")

def resolve_unique_surname(result, body, name):
    if not name or name not in body or body.count(name[0])!=1:
        return result
    pattern=re.compile("^"+re.escape(name[0])+"(?:老师|教授|博导|不建议|建议)")
    for item in result.get("items",[]):
        if (item.get("target_match")=="uncertain" and item.get("label")=="lead"
            and item.get("review_value") is True and item.get("quote_valid")
            and pattern.search(item.get("quote",""))):
            item["target_match"]="confirmed"
            item["attribution_method"]="unique_surname_in_explicit_note"
            item["target_basis"]="原帖仅一次出现目标姓氏且点名"+name+"；评论以该姓氏称呼"
            item["identity_verification"]="context_inference_author_role_unverified"
    return result

def search_variants(mentor, revisit_gaps=False):
    variants=[("","综合"),("导师评价","综合"),("学生评价","综合"),("导师评价","最多评论")]
    if revisit_gaps:
        for source in mentor.get("sources",[]):
            title=source.get("title","").strip()
            candidate=(title[:50],"综合")
            if title and candidate not in variants and not PUBLICITY.search(title):
                variants.append(candidate)
            if len(variants)>=6:break
    return variants

def identity_context(title, body, name):
    fragments=[title,body[:220],body[-180:]]
    start=body.find(name)
    if start>=0:fragments.append(body[max(0,start-80):start+len(name)+100])
    return " ".join(fragments)

def persist(data,path):
    if "model_usage" in data:
        data["total_tokens"]=sum(call["usage"].get("total_tokens",0) for call in data["model_usage"])
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(path)

def config():
    values={}
    for line in (ROOT.parents[1]/"baoyan-survey"/".env").read_text(encoding="utf-8-sig").splitlines():
        if line.startswith(("DEEPSEEK_API_KEY=","DEEPSEEK_MODEL=")):
            key,value=line.split("=",1)
            values[key]=value.strip().strip("\"'")
    return values

def evidence_key(note_id,text):
    return hashlib.sha256((note_id+"\n"+text).encode()).hexdigest()[:20]

def run(limit, revisit_gaps=False):
    path=ROOT/"mentor-comment-collection.json"
    report=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
        "mentors":{},"model_usage":[],"policy":"first10_including_replies","goal_per_mentor":3}
    roster=json.loads((ROOT/"state.json").read_text(encoding="utf-8"))["mentors"]
    report["roster_count"]=len(roster)
    report["status"]="running"
    persist(report,path)
    if not core.xhs("login/status")["data"].get("is_logged_in"):
        report["status"]="login_required";persist(report,path);return
    cfg=config()
    done=0
    # Fixed prompt requires explicit target attribution, including for vague praise.
    base_prompt=core.PROMPT
    core.PROMPT += '\n每项另加review_value布尔值，涉及学生读研的指导、带学生、组内氛围、毕业、经费、申请接触或是否建议选择导师的评论可为true；笼统好坏和建议保留lead，亲历身份另行标记；学术声望、论文方向、行政职务、合照、师承均为false。每项另加target_match，只能是confirmed/uncertain/other。confirmed要求原帖明确点名唯一目标或该评论明确说目标且上下文无歧义。多导师帖的简称若在原帖名单中能唯一对应目标，可confirmed并写明依据；多个可能对象时uncertain。student只表示作者自述亲历候选。'
    for mid,mentor in roster.items():
        if done>=limit:break
        name=mentor["name"];school=mentor["institution"]
        row=report["mentors"].setdefault(mid,{"name":name,"school":school,"posts":[],"comments":[],"queries":[]})
        if row.get("status")=="goal_met":continue
        if row.get("status")=="searched_with_gap" and not revisit_gaps:continue
        done+=1
        row["status"]="running"
        candidates={}
        for source in mentor.get("sources",[]):
            url=source.get("url","")
            match=re.search(r"/(?:explore|discovery/item)/([0-9a-f]{24})",url)
            if match:candidates[match.group(1)]=source
        variants=search_variants(mentor,revisit_gaps)
        for suffix,sort_by in variants:
            if len(row["comments"])>=3:break
            query=(school+" "+name+" "+suffix).strip()
            old=next((q for q in row["queries"] if q["query"]==query and q.get("sort_by","综合")==sort_by),None)
            if old and old.get("status")=="complete":continue
            qrow=old or {"query":query,"sort_by":sort_by,"status":"running"}
            if not old:row["queries"].append(qrow)
            persist(report,path)
            try:
                feeds=core.xhs("feeds/search",{"keyword":query,"filters":{"sort_by":sort_by}})["data"]["feeds"]
                qrow["results"]=[{"id":f.get("id"),"title":f.get("noteCard",{}).get("displayTitle","")} for f in feeds]
                # Read explicit target titles or known cached sources first.
                ranked=sorted(feeds,key=lambda f:(f.get("id") in candidates,
                    name in f.get("noteCard",{}).get("displayTitle",""),
                    bool(ASKING.search(f.get("noteCard",{}).get("displayTitle","")))),reverse=True)
                attempts=0
                for feed in ranked:
                    nid=feed.get("id")
                    if not re.fullmatch("[0-9a-f]{24}",nid or "") or not feed.get("xsecToken"):continue
                    previous=next((p for p in row["posts"] if p["note_id"]==nid),None)
                    if previous and previous.get("status") not in {"reading","failed"}:continue
                    if previous:row["posts"].remove(previous)
                    title=feed.get("noteCard",{}).get("displayTitle","")
                    if PUBLICITY.search(title) and not REVIEW_SIGNAL.search(title):continue
                    if attempts>=3:break
                    attempts+=1
                    post={"note_id":nid,"title":title,"status":"reading","query":query,"sort_by":sort_by}
                    row["posts"].append(post);persist(report,path)
                    capture=core.PRIVATE/(nid+"-initial10.json")
                    try:
                        if capture.exists():data=core.unpack(json.loads(capture.read_text()))
                        else:
                            raw=core.xhs("feeds/detail",{"feed_id":nid,"xsec_token":feed["xsecToken"],"load_all_comments":False})
                            capture.write_text(json.dumps(raw,ensure_ascii=False))
                            data=core.unpack(raw)
                        body=data["note"].get("desc","")
                        # Inspect identity-bearing positions before sending content to evaluator.
                        preview=identity_context(title,body,name)
                        if name not in preview:
                            post["status"]="target_identity_unconfirmed";persist(report,path);continue
                        if PUBLICITY.search(preview) and not REVIEW_SIGNAL.search(preview):
                            post["status"]="publicity";persist(report,path);continue
                        selected=core.select_comments(data.get("comments",{}).get("list",[]))
                        post.update(read_count=len(selected),scope="initial_first10",selected_comments=selected)
                        if not selected:
                            post["status"]="initial_empty";persist(report,path);continue
                        result,usage=core.evaluate(selected,preview,name,school,cfg)
                        report["model_usage"].append({"mentor_id":mid,"note_id":nid,"usage":usage})
                        post["raw_evaluation"]=result;persist(report,path)
                        result=resolve_unique_surname(core.audit(result,selected),body,name)
                        post.update(status="evaluated",evaluation=result)
                        proposed=result.get("query_suffix","").strip()[:50]
                        if result.get("next_action")=="search" and proposed and (proposed,"综合") not in variants and len(variants)<6:
                            variants.append((proposed,"综合"))
                        indexed={c["id"]:c for c in selected}
                        for item in result["items"]:
                            if item.get("review_value") is not True or item.get("target_match")!="confirmed" or item["label"] not in {"student","lead"} or not item["quote_valid"] or not item.get("quote"):continue
                            eid=evidence_key(nid,item["quote"])
                            if any(c["evidence_id"]==eid for c in row["comments"]):continue
                            row["comments"].append({"evidence_id":eid,"note_id":nid,
                              "url":"https://www.xiaohongshu.com/explore/"+nid,
                              "comment_index":item["id"],"quote":item["quote"],
                              "label":item["label"],"target_basis":item.get("target_basis"),
                              "firsthand_quote":item.get("firsthand_quote",""),
                              "verification":"model_attribution_quote_checked"})
                        persist(report,path)
                        if len(row["comments"])>=3:break
                    except urllib.error.HTTPError:raise
                    except Exception as exc:
                        post.update(status="failed",error=type(exc).__name__);persist(report,path)
                qrow["status"]="complete"
            except Exception as exc:
                qrow.update(status="failed",error=type(exc).__name__)
                row["status"]="retry_required"
                report["status"]="verification_required" if getattr(exc,"verification_required",False) else "acquisition_or_model_failure"
                qrow["http_code"]=getattr(exc,"code",None)
                qrow["service_code"]=getattr(exc,"service_code",None)
                qrow["verification_required"]=getattr(exc,"verification_required",False)
                persist(report,path)
                print(name,"blocked",type(exc).__name__,flush=True)
                return
        row["status"]="goal_met" if len(row["comments"])>=3 else "searched_with_gap"
        row["gap"]=max(0,3-len(row["comments"]))
        report["total_tokens"]=sum(u["usage"].get("total_tokens",0) for u in report["model_usage"])
        persist(report,path)
        print(mid,name,row["status"],len(row["comments"]),"tokens",report["total_tokens"],flush=True)
    report["status"]="batch_finished"
    persist(report,path)
    core.PROMPT=base_prompt

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit-mentors",type=int,default=3)
    parser.add_argument("--revisit-gaps",action="store_true")
    parser.add_argument("--root",type=pathlib.Path,default=ROOT,help="Roster and report directory")
    args=parser.parse_args()
    ROOT=args.root
    run(args.limit_mentors,args.revisit_gaps)
