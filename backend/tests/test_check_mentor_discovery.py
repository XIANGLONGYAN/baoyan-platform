"""Offline checks for the manual mentor discovery acceptance script."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    'check_mentor_discovery', Path(__file__).resolve().parents[2] / 'scripts/check_mentor_discovery.py')
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


def job(result):
    return {'status': 'partial', 'result': result}


def test_topic_result_without_college_is_accepted():
    result = job({'college': None, 'candidates': [{'school': '天津大学', 'department': '化工学院'}],
                  'usage': {'model_requests': 3, 'audit_requests': 2, 'fetch_requests': 4, 'search_requests': 2}})
    assert script.verify_result(result, 'tianjin') is False


def test_roster_result_with_college_faculty_and_no_candidates_is_accepted():
    result = job({'college': {'school': '天津大学', 'department': '化工学院',
                              'directory_source_ids': ['S1'], 'profiles_checked': 3,
                              'faculty': [{'name': '张老师', 'url': ''}]},
                  'candidates': [],
                  'usage': {'model_requests': 3, 'audit_requests': 2, 'fetch_requests': 4}})
    assert script.verify_result(result, 'tianjin') is True


@pytest.mark.parametrize('report', [
    {'college': {'school': '天津大学', 'department': '化工学院', 'directory_source_ids': ['S1'],
                 'profiles_checked': 3, 'faculty': []}, 'candidates': [],
     'usage': {'model_requests': 3, 'audit_requests': 2, 'fetch_requests': 4}},
    {'college': {'school': '另一大学', 'department': '化工学院', 'directory_source_ids': ['S1'],
                 'profiles_checked': 3, 'faculty': [{'name': '张老师', 'url': ''}]}, 'candidates': [],
     'usage': {'model_requests': 3, 'audit_requests': 2, 'fetch_requests': 4}},
    {'college': {'school': '天津大学', 'department': '其他学院', 'directory_source_ids': ['S1'],
                 'profiles_checked': 3, 'faculty': [{'name': '张老师', 'url': ''}]}, 'candidates': [],
     'usage': {'model_requests': 3, 'audit_requests': 2, 'fetch_requests': 4}},
    {'college': {'directory_source_ids': ['S1'], 'profiles_checked': 3,
                 'faculty': [{'name': '张老师', 'url': ''}]}, 'candidates': [],
     'usage': {'model_requests': 3, 'audit_requests': 2, 'fetch_requests': 4}},
    {'college': None, 'candidates': [],
     'usage': {'model_requests': 3, 'audit_requests': 2, 'fetch_requests': 4, 'search_requests': 1}},
    {'college': None, 'candidates': [{'school': '另一大学', 'department': '化工学院'}],
     'usage': {'model_requests': 3, 'audit_requests': 2, 'fetch_requests': 4, 'search_requests': 1}},
])
def test_incomplete_results_are_rejected(report):
    with pytest.raises(AssertionError):
        script.verify_result(job(report), 'tianjin')
