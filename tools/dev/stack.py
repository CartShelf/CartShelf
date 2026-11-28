"""Stack commits onto a base in a separate worktree, for a push: one call instead of a dozen git commands.

    python tools/dev/stack.py BASE HASH [HASH ...] [--worktree DIR] [--from REPO ...] [--no-check]

Makes a detached worktree of this repo at BASE (default DIR: dev_data/stacks/stack-<base>-<time>, gitignored) and
cherry-picks the HASHes in the order given. A hash this repo doesn't have is looked for in the --from repos
(clones in sessions' scratchpads; the repo's own worktrees share its objects already) and fetched by its full id.
Prints one line per commit:
    ok       9df6898 -> 1a2b3c4  Dev: test_brief says ...
    dropped  3085462             (already in BASE: nothing left to apply)
    CONFLICT 52fa251             Dev: ...   files: tools/dev/x.py, tests/test_x.py
then runs push_check (the worktree's own tools/dev/push_check.py, so its picture checks see the stacked files)
on BASE..the new HEAD, and says where the worktree is. On a conflict it stops: the pick is aborted, so the worktree
stays at the last good commit, and nothing after it is applied. Merge commits are refused.
It NEVER pushes, and never touches the shared checkout: no branch is made or moved, its index and files stay as they
are (a worktree has its own; the only shared things are new objects and the worktree's entry, `git worktree remove
DIR` when done). Exit 0 all picked + push_check PASS, 1 a conflict / missing commit / push_check FAIL, 2 bad usage.
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def git(*args, cwd=None, check=False, timeout=120):
    r = subprocess.run(["git", *args], cwd=cwd or REPO, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip().splitlines()[-1:] or ['failed']}")
    return r


def full_id(ref, cwd):
    """The commit's full id in that repo, or '' when it has none."""
    r = git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=cwd)
    return r.stdout.strip() if r.returncode == 0 else ""


def find(ref, where, sources):
    """Make `ref` available in the worktree: (full id, where it came from) or ('', why not)."""
    have = full_id(ref, where)
    if have:
        return have, ""
    for src in sources:
        sha = full_id(ref, src)
        if not sha:
            continue
        r = git("fetch", "--quiet", "--no-tags", str(src), sha, cwd=where)
        if r.returncode == 0 and full_id(sha, where):
            return sha, f" (fetched from {src})"
    return "", "not in this repo" + (" nor in " + ", ".join(str(s) for s in sources) if sources else
                                      " (add --from CLONE for a clone that has it)")


def subject(sha, cwd):
    return git("log", "-1", "--format=%s", sha, cwd=cwd).stdout.strip()


def pick(sha, where):
    """('ok', new id) / ('dropped', '') / ('conflict', files) / ('error', message)."""
    if len(git("rev-list", "--parents", "-n", "1", sha, cwd=where).stdout.split()) > 2:
        return "error", "a merge commit: not stacked (pick its parts instead)"
    before = full_id("HEAD", where)
    r = git("cherry-pick", "--empty=drop", sha, cwd=where)
    if r.returncode == 0:
        after = full_id("HEAD", where)
        return ("dropped", "") if after == before else ("ok", after)
    files = git("diff", "--name-only", "--diff-filter=U", cwd=where).stdout.split()
    git("cherry-pick", "--abort", cwd=where)
    if not files:
        text = (r.stderr or r.stdout).strip().splitlines()
        return "error", (text[-1] if text else "cherry-pick failed")
    return "conflict", files


def push_check(base, head, where):
    """push_check's text and exit code. Two runs, both needed: the worktree's own copy (its picture checks see the
    stacked files) and this checkout's with --no-art (it finds ../steamgrid/.sgdb_key, which a worktree elsewhere
    can't, so the key-value scan isn't skipped; the commits are the same objects). Either FAIL = FAIL."""
    own = where / "tools" / "dev" / "push_check.py"
    runs = [(own if own.is_file() else REPO / "tools" / "dev" / "push_check.py", where, []),
            (REPO / "tools" / "dev" / "push_check.py", REPO, ["--no-art"])]
    texts, worst = [], 0
    for tool, cwd, extra in runs:
        r = subprocess.run([sys.executable, str(tool), f"{base}..{head}", *extra], cwd=cwd, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=600)
        texts.append(("(stacked files) " if not extra else "(this checkout, keys) ") + (r.stdout + r.stderr).strip())
        worst = max(worst, r.returncode)
    return "\n".join(texts), worst


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("base", help="the commit to stack onto (e.g. origin/main)")
    ap.add_argument("hashes", nargs="+", help="commits to cherry-pick, in this order")
    ap.add_argument("--worktree", help="where the new worktree goes (must not exist or be empty)")
    ap.add_argument("--from", dest="sources", nargs="+", default=[], metavar="REPO",
                    help="other clones to fetch missing commits from")
    ap.add_argument("--no-check", action="store_true", help="skip push_check at the end")
    a = ap.parse_args(argv)

    base = full_id(a.base, REPO)
    if not base:
        print(f"bad usage: no commit {a.base!r} in {REPO}", file=sys.stderr)
        return 2
    sources = []
    for s in a.sources:
        p = Path(s).resolve()
        if git("rev-parse", "--git-dir", cwd=p).returncode if p.is_dir() else True:
            print(f"bad usage: --from {s}: not a git repo", file=sys.stderr)
            return 2
        sources.append(p)
    where = Path(a.worktree).resolve() if a.worktree else \
        REPO / "dev_data" / "stacks" / f"stack-{base[:7]}-{time.strftime('%Y%m%d-%H%M%S')}"
    if where.exists() and any(where.iterdir()):
        print(f"bad usage: {where} exists and isn't empty: pick another --worktree", file=sys.stderr)
        return 2
    where.parent.mkdir(parents=True, exist_ok=True)
    r = git("worktree", "add", "--detach", "--quiet", str(where), base)
    if r.returncode:
        print(f"couldn't make the worktree: {(r.stderr or r.stdout).strip()}", file=sys.stderr)
        return 2

    code, n = 0, 0
    for ref in a.hashes:
        sha, how = find(ref, where, sources)
        if not sha:
            print(f"MISSING  {ref:<8}             {how}")
            code = 1
            break
        what, info = pick(sha, where)
        text = subject(sha, where)
        if what == "ok":
            n += 1
            print(f"ok       {sha[:7]} -> {info[:7]}  {text}{how}")
        elif what == "dropped":
            print(f"dropped  {sha[:7]}             (already in {a.base}: nothing left to apply)  {text}")
        elif what == "conflict":
            print(f"CONFLICT {sha[:7]}             {text}   files: {', '.join(info)}")
            code = 1
            break
        else:
            print(f"ERROR    {sha[:7]}             {text}   {info}")
            code = 1
            break
    head = full_id("HEAD", where)
    if code:
        rest = a.hashes[a.hashes.index(ref) + 1:]
        print(f"stopped: nothing after {ref} applied" + (f" ({' '.join(rest)} not tried)" if rest else "")
              + f"; the worktree stays at {head[:7]}, the last good commit")
    elif not a.no_check:
        if n:
            text, rc = push_check(base, head, where)
            print("push_check " + text.replace("\n", "\n  "))
            code = 0 if rc == 0 else 1
        else:
            print("push_check: nothing stacked, nothing to check")
    print(f"worktree: {where} at {head[:7]} ({n} commit(s) on {a.base}); nothing pushed. When done: "
          f"git worktree remove \"{where}\"")
    return code


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _usage import logged
    sys.exit(logged("stack", main))
