import subprocess
import sys

sys.exit(subprocess.run(["uv", "run", "pytest"], check=False).returncode)
