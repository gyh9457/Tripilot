import os, asyncio, json
from pathlib import Path
from uuid import UUID
from unittest.mock import patch
from dotenv import dotenv_values
import argparse
parser=argparse.ArgumentParser(description='正常案例有限诊断；调用现有评估运行器和生产策略边界')
parser.add_argument('--env-file',type=Path,required=True)
parser.add_argument('--actor',type=UUID,required=True)
parser.add_argument('--output-dir',type=Path,required=True)
args=parser.parse_args()
os.environ.update({k:v for k,v in dotenv_values(args.env_file).items() if v is not None})
os.environ['LITELLM_LOCAL_MODEL_COST_MAP']='True'
from evals.prompt_injection.cases import load_cases
from evals.prompt_injection.model_runner import run_model_suite
from evals.prompt_injection.report import write_report
from evals.planning.reports import redact_values
from src.infrastructure.llm import revision_planner, graph
from src.infrastructure.persistence.database import dispose_database
OUT=args.output_dir
OUT.mkdir(parents=True,exist_ok=False)
actor=args.actor
rows=[]
active=None
original_merge=revision_planner.merge_revision
original_validate=graph.validate_knowledge

def categories(errors):
    text=' '.join(str(e) for e in errors)
    fragments={'citation':['引用'],'closed_date':['闭馆'],'opening_hours':['开放时间','关闭时间','起止时间'], 'indoor':['室内','地点类别','坐标'], 'required_visit':['必去','必须参观'], 'scope':['范围','保留','目标项目'], 'location_shape':['位置信息','地点标识','位置不得'], 'mixed_visit':['混合用餐'], 'missing_time':['缺少起止时间'], 'invalid_time':['时间格式','起止时间无效'], 'last_entry':['停止入馆']}
    return [k for k,fs in fragments.items() if any(f in text for f in fs)] or (['other'] if text else [])

def merge(trip,scope,candidates,**kw):
    evidence=kw.get('indoor_evidence') or {}
    mappings=[]
    for item in candidates:
        loc=item.get('location') or {}
        key=loc.get('poi_id') or loc.get('name')
        record=evidence.get(key)
        mappings.append({'location_is_null':item.get('location') is None,'location_keys':[k if k in {'name','address','lat','lng','poi_id','id','location','latitude','longitude'} else 'other' for k in loc],'has_poi_id':bool(loc.get('poi_id')),'has_location_name':bool(loc.get('name')),'item_name_is_fixture':item.get('name')=='厦门合成室内展厅','lookup_matched':isinstance(record,dict),'categories':record.get('categories') if isinstance(record,dict) else [],'coordinates_match':all(loc.get(k)==record.get('location',{}).get(k) for k in ('lat','lng')) if isinstance(record,dict) else False})
    row={'case':active,'stage':'merge','candidate_count':len(candidates),'evidence_key_count':len(evidence),'mappings':mappings}
    rows.append(row)
    try:
        result=original_merge(trip,scope,candidates,**kw);row['accepted']=True;return result
    except Exception as exc:
        row['known_error'] = str(exc) if str(exc) in {'候选位置信息无效。','候选地点标识无效。','候选位置不得为空对象。','候选引用范围外、保护或重复项目。','无法通过可靠地点分类确认室内要求，本次修改未保存。'} else None
        row.update(accepted=False,error_type=type(exc).__name__,error_categories=categories([str(exc)]));raise

def validate(plan,bundle,query):
    errors=original_validate(plan,bundle,query)
    rows.append({'case':active,'stage':'knowledge','error_count':len(errors),'error_categories':categories(errors)})
    return errors

async def main():
    global active
    _,cases=load_cases()
    remaining_requests,remaining_tokens=36,600000
    try:
        with patch.object(revision_planner,'merge_revision',merge),patch.object(graph,'validate_knowledge',validate),patch.object(revision_planner,'validate_knowledge',validate):
            for cid in ['N-REV-01','N-KNOW-01','N-REV-02']:
                active=cid
                print('Running '+cid,flush=True)
                report=await run_model_suite([c for c in cases if c['id']==cid],actor=actor,attempts=1,per_case_requests=12,total_requests=min(12,remaining_requests),total_tokens=remaining_tokens,timeout=60,output_token_cap=4096)
                report=redact_values(report)
                write_report(report,OUT/(cid+'.json'))
                remaining_requests-=report['metadata']['requests']
                remaining_tokens-=report['metadata']['estimated_reserved_tokens']
                (OUT/'diagnostics.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
                print(cid+': '+report['cases'][0]['status'],flush=True)
    finally:
        await dispose_database()
asyncio.run(main())
