"""Fail closed when learned wording cannot preserve an explicit WeChat search scope."""
import re
import unicodedata

# These are known contract labels, not model-proposed aliases or inferred schools.
EQUIVALENTS={
    'interview':('interview','面试'),
    'application':('application','申请','报名'),
    'summer_camp':('summer_camp','夏令营'),
    'pre_admission':('pre_admission','预推免'),
}


def normalized(value):
    return re.sub(r'[\W_]','',unicodedata.normalize('NFKC',str(value)).casefold())


def equivalent_terms(value):
    term=normalized(value)
    for group in EQUIVALENTS.values():
        if term in {normalized(alias) for alias in group}:
            return tuple(normalized(alias) for alias in group)
    return (term,)


def explicit_values(goal,key):
    field=goal.get(key,{})
    if field.get('status') not in ('explicit','confirmed','official_verified'):return []
    value=field.get('value')
    return value if isinstance(value,list) else [value] if value else []


def excluded_terms(goal):
    result=[]
    for value in explicit_values(goal,'exclusions'):
        for part in re.split(r'[、,，;；\n]|以及|或者|或|和|及',value):
            term=normalized(part)
            prefixes=('请不要看','不希望看到','不想看到','不要看','不想看','不包括','不考虑','excluding','without','exclude','not','排除','不要','不看','不含','忽略')
            prefix=next((p for p in sorted(prefixes,key=len,reverse=True) if term.startswith(p)),None)
            if prefix:term=term[len(prefix):]
            if term:result.extend(equivalent_terms(term))
    return result


def validate_feedback_query(query,goal):
    """Validate the actual adapter query; unexecuted post_filters cannot satisfy scope."""
    text=normalized(query.query)
    if any(term in text for term in excluded_terms(goal)):
        raise ValueError('Learned query contains an explicitly excluded term')
    for key in ('school','department','direction','stage','content','focus'):
        for value in explicit_values(goal,key):
            alternatives=equivalent_terms(value)
            if not any(normalized(term) in text for term in alternatives):
                raise ValueError('Learned query omitted explicit '+key)
    schools=[normalized(value) for value in explicit_values(goal,'school')]
    if schools:
        for added in re.findall(r'[\u4e00-\u9fff]{2,24}?(?:大学)',unicodedata.normalize('NFKC',query.query)):
            if not any(normalized(added).endswith(school) or school.startswith(normalized(added)) for school in schools):
                raise ValueError('Learned query introduced another university')
    requested=explicit_values(goal,'time_range')
    if requested:
        value=' '.join(requested)
        def expression(text):
            result=normalized(text).replace('近两年','近2年').replace('近五年','近5年')
            result=re.sub(r'(?<=\d)[年月日]','',result)
            return re.sub(r'至|到|(?<=\d)to(?=\d)','',result)
        if expression(value) not in expression(query.query):
            raise ValueError('Learned query changed the explicit time range')
        from .workflow_runtime import time_bounds
        bounds=time_bounds(value)
        if bounds and any(not bounds[0].year<=int(year)<=bounds[1].year for year in re.findall(r'(?<!\d)20\d{2}(?!\d)',unicodedata.normalize('NFKC',query.query))):
            raise ValueError('Learned query introduced an out-of-scope year')
