import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[2]/'scripts/mentor_knowledge_base'))
from reconcile_homepage_master import repair_candidate


def test_documented_shift_requires_raw_cells_known_school_and_all_sources():
    mentor={'institution':'张三','name':'化工学院','department':'甲大学'}
    source={'file':'导师评价.xlsx','sheet':'导师评价','row':62761,'values':['张三','甲大学','化工学院']}
    assert repair_candidate(mentor,[source],{'甲大学'})==('甲大学','张三','化工学院')
    assert repair_candidate(mentor,[source],set()) is None
    assert repair_candidate(mentor,[{**source,'row':100}],{'甲大学'}) is None
    assert repair_candidate(mentor,[source,{**source,'values':['李四','甲大学','化工学院']}],{'甲大学'}) is None
    assert repair_candidate(mentor,[],{'甲大学'}) is None
