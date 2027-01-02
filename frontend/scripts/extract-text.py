"""Lists the English text of every screen: what the Arabic dictionary has to cover.

It reads the source rather than running it, so it finds more than is ever shown: a
string that never reaches the screen costs nothing but its line in the list. Text with
a value in the middle is listed as a pattern, with {0}, {1} where the values go.

    python scripts/extract-text.py            # prints what has no Arabic yet
    python scripts/extract-text.py --all      # prints everything found
"""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent / "src"
CODE = re.compile(
    r"=>|[={}\[\]|]|;\s*(\n|$)|^\s*(import|export|const|return|function|if|else|type|interface)\b"
)
WORD = re.compile(r"[A-Za-z]{2}")


def is_text(value: str) -> bool:
    """Whether a string reads like something a person is shown."""
    value = value.strip()
    if len(value) < 2 or not WORD.search(value) or CODE.search(value):
        return False
    # Pieces of code that sit between two braces or tags.
    if value[0] in "),:.?&|*+" or re.search(r"\.tsx?'|/\*|\*/| \? | => |\bfrom '|apiFetch|\) :|^-\w+-", value):
        return False
    if re.search(r"^(as|typeof|keyof|extends|await|new|null|undefined|true|false)\b", value):
        return False
    if "('" in value or ".test(" in value or value.startswith("$") or value.endswith(" $"):
        return False
    if value.startswith(("/", "./", "../", "http", "@", "#", ".")) or "::" in value:
        return False
    if re.fullmatch(r"[a-z0-9_.:/-]+", value):  # a code, a path, an identifier
        return False
    if re.fullmatch(r"[A-Z0-9_-]+", value) and len(value) > 3:  # a constant
        return False
    return bool(re.search(r"[a-z]", value))


def clean(value: str) -> str:
    value = value.replace("&apos;", "'").replace("&quot;", '"').replace("&amp;", "&")
    value = value.replace("\\'", "'").replace('\\"', '"')
    return re.sub(r"\s+", " ", value).strip()


def texts_of(source: str) -> set[str]:
    found: set[str] = set()
    # Text between tags, and between a tag or a value and the next tag or value.
    for match in re.finditer(r"(?<=[>}])([^<>{}`]+)(?=[<{])", source):
        if is_text(match.group(1)):
            found.add(clean(match.group(1)))
    # Quoted strings.
    for match in re.finditer(r"'((?:[^'\\\n]|\\.)+)'|\"((?:[^\"\\\n]|\\.)+)\"", source):
        value = match.group(1) or match.group(2)
        if is_text(value) and (" " in value.strip() or re.match(r"[A-Z][a-z]", value)):
            found.add(clean(value))
    # Template strings: with values they become patterns.
    for match in re.finditer(r"`((?:[^`\\]|\\.)*)`", source):
        parts = re.split(r"\$\{(?:[^{}]|\{[^{}]*\})*\}", match.group(1))
        if len(parts) == 1:
            if is_text(parts[0]) and " " in parts[0].strip():
                found.add(clean(parts[0]))
            continue
        words = "".join(parts)
        if not is_text(words) or not re.search(r"[A-Za-z]{3}", words) or "/" in parts[0][:1]:
            continue
        if re.search(r"[?&=]\w|/\w+/|^\s*[a-z-]+$", words):  # an address or a query
            continue
        pattern = "".join(
            part + ("{%d}" % index if index < len(parts) - 1 else "")
            for index, part in enumerate(parts)
        )
        found.add(clean(pattern))
    return found


def main() -> None:
    found: set[str] = set()
    for path in sorted(ROOT.rglob("*.tsx")) + sorted(ROOT.rglob("*.ts")):
        if ".test." in path.name or "i18n" in path.parts or path.name.endswith(".d.ts"):
            continue
        found |= texts_of(path.read_text(encoding="utf-8"))
    have = set()
    for name in ("ar.ts", "ar-screens.json"):
        file = ROOT / "i18n" / name
        if file.suffix == ".json" and file.exists():
            have |= set(json.loads(file.read_text(encoding="utf-8")))
        elif file.exists():
            have |= set(re.findall(r"^\s+'?((?:[^':\n]|\\')+?)'?: ", file.read_text(encoding="utf-8"), re.M))
    wanted = sorted(found if "--all" in sys.argv else found - have, key=str.lower)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(wanted, ensure_ascii=False, indent=0))
    print(f"{len(wanted)} strings", file=sys.stderr)


main()
