import subprocess

import yaml


def git(repo, *args):
    """Return the output, or None when Git cannot answer."""
    if not repo.is_dir():
        return None
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def read_settings(repo, commit, file):
    """Return the simple top-level settings of a YAML file, or None if unreadable."""
    text = git(repo, "show", f"{commit}:{file}")
    if text is None:
        return None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict):
        return None
    return {str(key): str(value) for key, value in data.items()
            if isinstance(value, (str, int, float, bool))}
