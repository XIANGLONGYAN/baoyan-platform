import { ChevronDown } from 'lucide-react';
import {useId,useState} from 'react';
import type {Intent} from '../mentor-intents/api';

export function IntentPicker({items,value,onChange,loading}:{items:Intent[];value:string;onChange:(id:string)=>void;loading:boolean}){
 const id=useId(),[open,setOpen]=useState(false),[query,setQuery]=useState(''),[active,setActive]=useState(-1);
 const label=(item:Intent)=>['name','school','department'].map(key=>item.preferences.personal_info?.[key as 'name'|'school'|'department']||item.target[key as 'name'|'school'|'department']).filter(Boolean).join(' · ');
 const selected=items.find(item=>item.id===value);
 const matches=items.filter(item=>label(item).toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
 const choose=(item:Intent)=>{onChange(item.id);setQuery('');setOpen(false);setActive(-1);};
 return <div className="outreach-picker" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget)){setOpen(false);setQuery('');setActive(-1);}}}>
 <label htmlFor={id}>意向导师</label><div className="outreach-picker-field"><input id={id} role="combobox" aria-autocomplete="list" aria-expanded={open} aria-controls={`${id}-options`} aria-activedescendant={open&&active>=0&&matches[active]?`${id}-option-${active}`:undefined} autoComplete="off" placeholder={loading?'正在读取收藏夹…':'搜索姓名、学校或院系，选择意向导师'} value={open?query:selected?label(selected):''} onFocus={()=>{setOpen(true);setActive(-1);}} onChange={e=>{setQuery(e.target.value);setOpen(true);setActive(-1);if(value)onChange('');}} onKeyDown={e=>{
 if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();setOpen(true);setActive(n=>matches.length?Math.max(0,Math.min(matches.length-1,n+(e.key==='ArrowDown'?1:-1))):-1);}
 if(e.key==='Enter'&&open&&active>=0&&matches[active]){e.preventDefault();choose(matches[active]);}
 if(e.key==='Escape'){setOpen(false);setQuery('');setActive(-1);}
 }}/><span aria-hidden="true"><ChevronDown size={16} /></span></div>
 {open&&<div className="outreach-picker-menu"><ul id={`${id}-options`} role="listbox" aria-label="意向导师收藏夹">{matches.map((item,index)=><li key={item.id} id={`${id}-option-${index}`} role="option" aria-selected={value===item.id} className={active===index?'is-active':''} onMouseDown={e=>e.preventDefault()} onClick={()=>choose(item)}>{label(item)}</li>)}</ul>{!matches.length&&<p role="status">{loading?'正在读取收藏夹…':items.length?'没有匹配的意向导师':'收藏夹暂无意向导师，请先收藏导师。'}</p>}</div>}
 </div>;
}
