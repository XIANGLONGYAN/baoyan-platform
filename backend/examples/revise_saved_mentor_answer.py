"""Rephrase one saved mentor answer with the workbench DeepSeek model."""
import argparse
import asyncio
from pathlib import Path
from uuid import UUID

from baoyan.modules.information_search.mentor_answer import revise_saved
from baoyan.modules.information_search.workflow_store import WorkflowStore


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path)
    parser.add_argument('owner')
    parser.add_argument('task', type=UUID)
    parser.add_argument('turn', type=UUID)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error('The existing workflow database is required')
    print(asyncio.run(revise_saved(WorkflowStore(args.database), args.owner, args.task, args.turn)))
