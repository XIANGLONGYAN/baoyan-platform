"""Reject concrete method-preference-to-capability upgrades; not a full semantic judge."""
import re

CAP=r'熟悉|熟练|掌握|精通|擅长|proficient|familiar|skilled|expert'
FUTURE=r'尚未|还未|未掌握|不熟悉|不擅长|并不|希望|计划|愿意|意愿|拟|将学习|需要学习|想学习|unfamiliar|not\s+(?:yet\s+)?(?:familiar|proficient|skilled)|hope\s+to|plan\s+to|want\s+to|willing\s+to'
ALIASES={'编程与算法':['编程','算法','programming','algorithms'],'问卷与统计':['问卷','统计','survey','statistics'],'访谈与田野':['访谈','田野','interviewing','fieldwork'],'文本分析':['文本分析','text analysis'],'实验设计':['实验设计','experimental design'],'理论推导':['理论推导','theoretical derivation']}


def preference_conflicts(body,evidence):
    preferences=[e for e in evidence if e.role=='preference' and e.field_path and '.methods.' in e.field_path]
    reported=[part for e in evidence if e.role in ('self_report','attachment') for part in re.split(r'[。！？；，,\n]|(?<=[.!?])\s+',e.text)]
    sentences=re.split(r'[。！？；，,\n]|(?<=[.!?])\s+',body)
    conflicts=[]
    for preference in preferences:
        aliases=[preference.text,*ALIASES.get(preference.text,[])]
        for sentence in sentences:
            if not re.search(CAP,sentence,re.I) or re.search(FUTURE,sentence,re.I):continue
            for term in aliases:
                term=term.strip()
                if len(term)<2 or not re.search(re.escape(term),sentence,re.I):continue
                # Only proximity triggers; a paper's distant vocabulary does not prove an upgrade.
                pattern=rf'(?:{CAP})[^。！？；\n]{{0,24}}{re.escape(term)}|{re.escape(term)}[^。！？；\n]{{0,24}}(?:{CAP})'
                if not re.search(pattern,sentence,re.I):continue
                if any(re.search(re.escape(term),text,re.I) and re.search(CAP,text,re.I) and not re.search(FUTURE,text,re.I) for text in reported):continue
                conflicts.append({'span':sentence.strip(),'preference_id':preference.id,'method_intent':preference.text,'reason':'此来源只表明方法接受意向，没有同方法的已掌握/熟悉自述。'});break
    return conflicts[:8]
