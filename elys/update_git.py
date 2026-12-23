"""Fast-forward updates from the trusted upstream repository."""

import ast
import os
import subprocess
import threading
from typing import NamedTuple

from git import Repo
from git.exc import GitError, InvalidGitRepositoryError, NoSuchPathError

ORIGINS = {
    f"{prefix}{suffix}"
    for prefix in (
        "https://github.com/Mirezon/Gabriel",
        "git@github.com:Mirezon/Gabriel",
        "ssh://git@github.com/Mirezon/Gabriel",
    )
    for suffix in ("", ".git")
}
_LOCK = threading.Lock()


class UpdateError(RuntimeError):
    """An update could not be safely performed."""


class Preview(NamedTuple):
    branch: str
    current: str
    target: str
    titles: tuple[str, ...]
    count: int
    dirty: bool
    small: bool


def _version(repo, sha):
    try:
        source = (repo.commit(sha).tree / "elys/version.py").data_stream.read()
        for node in ast.parse(source).body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets
            ):
                value = ast.literal_eval(node.value)
                if isinstance(value, tuple) and len(value) >= 2 and all(
                    type(v) is int and v >= 0 for v in value
                ):
                    return value
    except (ValueError, SyntaxError, KeyError, TypeError, GitError):
        pass
    return None


def _fetch(repo, branch):
    if "origin" not in [r.name for r in repo.remotes]:
        raise UpdateError("Не найден источник обновлений origin.")
    urls = repo.git.remote("get-url", "--all", "origin").splitlines()
    if len(urls) != 1 or urls[0] not in ORIGINS:
        raise UpdateError("Источник origin должен указывать на Mirezon/Gabriel.")
    ref = f"refs/remotes/origin/{branch}"
    try:
        # Update only the remote-tracking ref. Never use a stale ref after a failure.
        subprocess.run(
            ["git", "fetch", "--no-tags", "--", urls[0], f"+refs/heads/{branch}:{ref}"],
            cwd=repo.working_dir,
            check=True,
            timeout=60,
            capture_output=True,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except subprocess.SubprocessError:
        raise UpdateError("Не удалось получить ветку Gabriel с GitHub.") from None
    return repo.commit(ref).hexsha


def _preview(repo):
    if repo.head.is_detached:
        raise UpdateError("Сначала переключитесь на ветку Gabriel.")
    branch = repo.active_branch.name
    current = repo.head.commit.hexsha
    target = _fetch(repo, branch)
    if not repo.is_ancestor(current, target):
        raise UpdateError("История ветки разошлась с источником обновлений.")
    revision = f"{current}..{target}"
    count = int(repo.git.rev_list("--count", revision))
    titles = tuple(
        (commit.summary or commit.hexsha[:8]) for commit in repo.iter_commits(revision, max_count=5)
    )
    old, new = _version(repo, current), _version(repo, target)
    small = bool(old and new and old[:2] == new[:2] and new >= old)
    return Preview(
        branch, current, target, titles, count,
        repo.is_dirty(untracked_files=True), small,
    )


def preview(root):
    try:
        with _LOCK, Repo(root, search_parent_directories=False) as repo:
            return _preview(repo)
    except (GitError, InvalidGitRepositoryError, NoSuchPathError, OSError, ValueError):
        raise UpdateError("Не удалось проверить обновления Git.") from None


def apply(root, branch, current, target):
    try:
        with _LOCK, Repo(root, search_parent_directories=False) as repo:
            state = _preview(repo)
            if (state.branch, state.current, state.target) != (branch, current, target):
                raise UpdateError("Состояние Git изменилось. Проверьте обновления заново.")
            if state.dirty:
                raise UpdateError("Перед обновлением сохраните локальные изменения.")
            if current == target or repo.head.commit.hexsha != current or repo.active_branch.name != branch:
                raise UpdateError("Состояние Git изменилось. Откройте меню заново.")
            old_requirements = _requirements(repo, current)
            new_requirements = _requirements(repo, target)
            repo.git.merge("--ff-only", "--no-autostash", "--no-overwrite-ignore", target)
            return old_requirements != new_requirements
    except (GitError, InvalidGitRepositoryError, NoSuchPathError, OSError, ValueError):
        raise UpdateError("Не удалось применить обновление Git.") from None


def _requirements(repo, sha):
    try:
        return (repo.commit(sha).tree / "requirements.txt").hexsha
    except KeyError:
        return None

def switch_branch(root, branch):
    if branch not in {"master", "beta", "dev"}:
        raise UpdateError("Неизвестная ветка Gabriel.")
    try:
        with _LOCK, Repo(root) as repo:
            if repo.head.is_detached or repo.is_dirty(untracked_files=True):
                raise UpdateError("Сначала сохраните локальные изменения и выберите ветку Git.")
            old = repo.head.commit.hexsha
            target = _fetch(repo, branch)
            if branch in repo.heads:
                if not repo.is_ancestor(repo.heads[branch].commit.hexsha, target):
                    raise UpdateError("У локальной ветки есть собственные коммиты.")
                repo.git.checkout("--no-overwrite-ignore", branch)
                repo.git.merge("--ff-only", "--no-autostash", "--no-overwrite-ignore", target)
            else:
                repo.git.checkout("--no-overwrite-ignore", "-b", branch, f"origin/{branch}")
            return _requirements(repo, old) != _requirements(repo, target)
    except (GitError, OSError, ValueError):
        raise UpdateError("Не удалось переключить ветку Gabriel.") from None


def rollback(root, number):
    if not 1 <= number <= 10:
        raise UpdateError("Выберите от 1 до 10 коммитов.")
    try:
        with _LOCK, Repo(root) as repo:
            if repo.head.is_detached or repo.is_dirty(untracked_files=True):
                raise UpdateError("Не удалось выполнить откат. Проверьте ветку и локальные изменения.")
            repo.git.reset("--keep", f"HEAD~{number}")
    except (GitError, OSError, ValueError):
        raise UpdateError("Не удалось выполнить откат Gabriel.") from None
