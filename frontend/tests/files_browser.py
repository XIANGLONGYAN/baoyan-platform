"""The former /files entry now redirects to the unified materials folder journey.

Profile-specific recognition and original-resume behavior remain covered by
profile_browser.py and session_switch_browser.py. New folder endpoints are
contract fixtures until the matching backend change is integrated.
"""
import os
from pathlib import Path
import materials_folders_browser as folders

folders.PROOF = Path(os.getenv('BAOYAN_UI_PROOF_ROOT', str(Path(__file__).resolve().parents[2] / 'var'))) / 'files-proof'

if __name__ == '__main__': folders.main()
