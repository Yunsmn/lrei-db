"""Enforce the "predict before you measure" rule (predictions/README.md) on a branch.

Usage: python .github/scripts/check_predictions.py <base-ref>

For every predictions/NN-*.md touched between <base-ref> and HEAD:
  1. the file name is NN-short-name.md and the file has a "## Prediction" section;
  2. a prediction that already exists on <base-ref> is never deleted, and its text above
     "## Result" is unchanged (only the Result section may be added or edited);
  3. a prediction created on this branch was first committed with an EMPTY Result section,
     i.e. the result was added in a later, separate commit.
Git history is the proof the handout asks for; this script just checks it automatically.
"""

import re
import subprocess
import sys

PRED_DIR = "predictions/"
NAME_RE = re.compile(r"^predictions/\d{2}-[a-z0-9][a-z0-9-]*\.md$")
RESULT_RE = re.compile(r"^## Result", re.MULTILINE)
LABEL_ONLY_RE = re.compile(r"^[^:]+:\s*$")  # template lines like "Measured:" with nothing after


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def show(rev: str, path: str) -> str | None:
    result = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True, text=True)
    return result.stdout.replace("\r\n", "\n") if result.returncode == 0 else None


def split(text: str) -> tuple[str, str]:
    """(prediction part, result part) of a prediction file."""
    match = RESULT_RE.search(text)
    if not match:
        return text.rstrip(), ""
    return text[: match.start()].rstrip(), text[match.start() :]


def result_is_filled(result_part: str) -> bool:
    for line in result_part.splitlines()[1:]:  # skip the "## Result ..." heading
        line = line.strip()
        if line and not LABEL_ONLY_RE.match(line) and not line.startswith("<!--"):
            return True
    return False


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    base = git("merge-base", sys.argv[1], "HEAD").strip()
    changed = git("diff", "--name-status", "--no-renames", base, "HEAD", "--", PRED_DIR)
    errors: list[str] = []
    checked = 0

    for line in changed.splitlines():
        status, path = line.split("\t", 1)
        if path == "predictions/README.md":
            continue
        checked += 1
        old = show(base, path)

        if status == "D":
            errors.append(f"{path}: committed predictions must never be deleted")
            continue
        if not NAME_RE.match(path):
            errors.append(f"{path}: name must be predictions/NN-short-name.md (lowercase, dashes)")
        new = show("HEAD", path) or ""
        if "## Prediction" not in new:
            errors.append(f"{path}: missing the '## Prediction' section (see the template)")

        if old is not None:
            if split(old)[0] != split(new)[0]:
                errors.append(
                    f"{path}: the prediction was edited after it was committed. "
                    "Revert it and write corrections under '## Result' instead."
                )
            continue

        # New on this branch: look at the commit that first added it.
        first = git("log", "--diff-filter=A", "--format=%H", f"{base}..HEAD", "--", path).split()
        if first:
            content = show(first[-1], path) or ""
            if result_is_filled(split(content)[1]):
                errors.append(
                    f"{path}: the Result was filled in the same commit that created the "
                    f"prediction ({first[-1][:7]}). Commit the prediction alone first, "
                    "then add the Result in a separate commit."
                )

    if errors:
        print("Prediction rule violations:")
        for error in errors:
            print(f"  - {error}")
        return 1
    print(f"OK: {checked} prediction file(s) checked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
