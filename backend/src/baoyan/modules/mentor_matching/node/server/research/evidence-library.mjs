import { digest, stable } from '../platform/profile.js';
import { compact, officialURL } from '../platform/search.js';

const sourceKey=id=>'research:source:'+id;
const mentorKey=id=>'research:mentor:'+id;
const versionKey=id=>'research:mentor-version:'+id;
const required=(value,label)=>{if(typeof value!=='string'||!value.trim())throw Error('缺少'+label);return value.trim();};
function timestamp(value){if(typeof value!=='string'||!Number.isFinite(Date.parse(value)))throw Error('来源时间无效');return new Date(value).toISOString();}

// Public research only. The caller supplies storage, so any selected workflow can use it.
// No student profile, inferred fit score, admissions or anonymous reviews are stored here.
export class EvidenceLibrary {
  constructor(store){this.store=store;}

  async saveSource(page) {
    const url=officialURL(page.url).href;
    if(page.source_type!=='official')throw Error('研究证据库只接受官网正文');
    const text=required(page.text,'官网正文'),checked_at=timestamp(page.checked_at),content_hash=digest(text);
    const id='src_'+digest(stable({url,content_hash}));
    const source={id,url,title:required(page.title,'网页标题'),text,content_hash,source_type:'official',checked_at,
      text_truncated:page.text_truncated===true,reader_version:'official-text.v1'};
    await this.store.create(sourceKey(id),source);
    // Identical content keeps its immutable snapshot, with a separate observation record.
    const observation={source_id:id,url,checked_at};
    await this.store.create('research:observation:'+digest(stable(observation)),observation);
    await this.store.add('research:sources',id,Date.parse(checked_at));
    return await this.getSource(id);
  }

  getSource(id){return this.store.get(sourceKey(id));}

  async checkReference(ref,{url=null,contains=null}={}) {
    if(!ref||typeof ref.source_id!=='string'||typeof ref.quote!=='string'||compact(ref.quote).length<6)throw Error('研究引用格式无效');
    const source=await this.getSource(ref.source_id);
    if(!source||!compact(source.text).includes(compact(ref.quote)))throw Error('引用未出现在已保存的官网正文中');
    if(url&&source.url!==url)throw Error('身份引用必须来自该导师的主主页');
    if(contains&&!compact(ref.quote).includes(compact(contains)))throw Error('身份引用缺少对应姓名或学校');
    return {source_id:source.id,quote:ref.quote};
  }

  // Identity is explicitly reviewed from a profile, never inferred from a paper author name.
  // This structural check does not replace an independent subject expert review.
  async saveMentor(input) {
    const name=required(input.name,'导师姓名'),school=required(input.school,'学校'),profile_url=officialURL(input.profile_url).href;
    if(input.identity_review?.method!=='assistant_source_review'&&input.identity_review?.method!=='human_source_review')throw Error('需要明确记录官网身份复核方式');
    const review={method:input.identity_review.method,notes:required(input.identity_review.notes,'身份复核说明'),reviewed_at:timestamp(input.identity_review.reviewed_at)};
    const nameRef=await this.checkReference(input.identity_evidence?.name,{url:profile_url,contains:required(input.source_name,'网页中姓名原话')});
    const schoolRef=await this.checkReference(input.identity_evidence?.school,{url:profile_url,contains:required(input.source_school,'网页中学校原话')});
    const research=[];
    for(const item of input.research||[]){
      const ref=await this.checkReference(item);
      // Labels are separately marked as indexing aids, not copied into factual conclusions.
      research.push({...ref,index_terms:(item.index_terms||[]).map(x=>required(x,'研究索引词')).slice(0,12),index_terms_origin:'curated_search_aid'});
    }
    if(!research.length)throw Error('至少需要一条研究方向原文');
    const id='mentor_'+digest(stable({school,profile_url}));
    const previous=await this.getMentor(id);
    if(previous&&previous.name!==name)throw Error('同一学校主页的姓名发生变化，需要单独复核，不自动覆盖身份');
    const mentor={id,name,school,profile_url,source_name:input.source_name,source_school:input.source_school,
      identity_evidence:{name:nameRef,school:schoolRef},identity_review:review,identity_status:'source_reviewed',research};
    const version='mv_'+digest(stable(mentor));
    const record={...mentor,version};
    await this.store.create(versionKey(version),record);
    await this.store.set(mentorKey(id),{id,version});
    await this.store.add('research:mentors',id,Date.parse(review.reviewed_at));
    return record;
  }

  async getMentor(id,{version=null}={}) {
    const pointer=version?{version}:await this.store.get(mentorKey(id));
    const record=pointer?await this.store.get(versionKey(pointer.version)):null;
    return record?.id===id?record:null;
  }

  async recall(terms,{limit=5}={}) {
    const query=[...new Set((Array.isArray(terms)?terms:[]).map(compact).filter(Boolean).map(x=>x.toLowerCase()))].slice(0,16);
    if(!query.length)return [];
    const candidates=[];
    // Bounded prototype scan; replace the index behind this interface for broad coverage.
    for(const id of await this.store.list('research:mentors',1000,true)){
      const mentor=await this.getMentor(id);if(!mentor)continue;
      const evidence=mentor.research.filter(item=>query.some(term=>compact(item.quote+' '+item.index_terms.join(' ')).toLowerCase().includes(term)));
      if(!evidence.length)continue;
      const matched_terms=query.filter(term=>evidence.some(item=>compact(item.quote+' '+item.index_terms.join(' ')).toLowerCase().includes(term)));
      const sourceIds=[...new Set([...evidence.map(x=>x.source_id),mentor.identity_evidence.name.source_id,mentor.identity_evidence.school.source_id])];
      const sources=[];for(const sourceId of sourceIds){const source=await this.getSource(sourceId);if(source)sources.push(source);}
      candidates.push({mentor,evidence,sources,matched_terms,retrieval_method:'keyword_and_curated_terms'});
    }
    // Ordering reflects query coverage only, never admissions likelihood or suitability.
    return candidates.sort((a,b)=>b.matched_terms.length-a.matched_terms.length||a.mentor.id.localeCompare(b.mentor.id)).slice(0,Math.max(1,Math.min(20,limit)));
  }
}
