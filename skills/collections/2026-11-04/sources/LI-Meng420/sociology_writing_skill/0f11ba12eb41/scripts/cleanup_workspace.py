import os
import glob
import sys
import shutil

def cleanup_workspace(scratch_dir):
    """
    Cleans up all intermediate files in the workspace while keeping final output.
    Deletes:
    - Intermediate python scripts (e.g. generate_paper_v1.py)
    - Intermediate docx files (except final_output.docx or those explicitly protected)
    - Intermediate md/txt files (like drafts, cards, reviews)
    """
    print(f"Starting cleanup in directory: {scratch_dir}")
    
    if not os.path.exists(scratch_dir):
        print("Directory does not exist. Nothing to clean.")
        return

    # Files we explicitly DO NOT want to delete (safeguards)
    protected_files = ['final_output.docx']

    deleted_count = 0

    # Patterns to match intermediate files
    patterns = [
        '*.py',       # All script generations
        '*_v*.docx',  # Versioned word documents
        '*.md',       # Drafts, cards, reviews
        '*.txt'       # Temporary notes
    ]

    for pattern in patterns:
        search_path = os.path.join(scratch_dir, pattern)
        for filepath in glob.glob(search_path):
            filename = os.path.basename(filepath)
            
            # Skip protected files
            if filename in protected_files:
                continue
                
            try:
                os.remove(filepath)
                print(f"Deleted intermediate file: {filename}")
                deleted_count += 1
            except Exception as e:
                print(f"Failed to delete {filename}: {e}")

    print(f"\nCleanup complete. Total files deleted: {deleted_count}")
    print("Only the final Word document and protected working files remain.")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python cleanup_workspace.py <scratch_directory>")
        sys.exit(1)
        
    scratch_dir = sys.argv[1]
    cleanup_workspace(scratch_dir)
