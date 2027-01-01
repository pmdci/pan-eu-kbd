"""Install Pan-European layouts for one Linux user. No desktop session required."""

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import stat
import sys
import tempfile
import termios
import textwrap
import tty
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
TITLE = "Pan-European Keyboard Layouts"
CREDITS = (
    ("Original layouts by And Clover (DOXdesk)", "doxdesk.com"),
    ("Ports and PMDCI layout by Pedro Innecco", "pedroinnecco.com"),
)
ACTION_STYLES = {
    "": ("[ ]", None),
    "Install": ("[X]", 32),
    "Keep": ("[=]", 34),
    "Update": ("[U]", 33),
    "Remove": ("[-]", 31),
}
REPOSITORY = "https://github.com/pmdci/pan-eu-kbd"


@dataclass(frozen=True)
class Layout:
    name: str
    author: str
    short: str
    description: str
    directory: str
    examples: tuple[str, ...] = ("Postfix  AltGr+A then ] → á",)

    @property
    def family(self):
        return self.name.rsplit("_", 1)[0]

    @property
    def variant(self):
        return self.name.rsplit("_", 1)[1]

    @property
    def title(self):
        return f"Pan-European {self.author} ({self.variant.upper()})"

    @property
    def menu_title(self):
        return f"Pan-European ({self.variant.upper()})"


# Only offer layouts with a complete Linux port.
LAYOUTS = {
    "uk": Layout(
        "paneu_doxdesk_uk", "DOXdesk", "EU",
        'British ISO · Postfix accents (letter first)',
        "DOXdesk_eurokb/UK",
    ),
    "us": Layout(
        "paneu_doxdesk_us", "DOXdesk", "EU",
        "US ANSI · Postfix accents (letter first)",
        "DOXdesk_eurokb/US",
    ),
    "pmdci-uk": Layout(
        "paneu_pmdci_uk", "PMDCI", "EU",
        "British ISO · Postfix and prefix accents, plus additional symbols",
        "PMDCI_eurokb/UK",
        ("Postfix  AltGr+A then ] → á", "Prefix  ' then a → á"),
    ),
}
OLD_NAMES = {"uk": "eurokb_uk", "us": "eurokb_us", "pmdci-uk": "pmdci_uk"}
HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
PLASMA = CONFIG / "kxkbrc"
XKB = CONFIG / "xkb"
REGISTRY = XKB / "rules/evdev.xml"
GTK = CONFIG / "gtk-3.0/Compose"
STATE = CONFIG / "pan-eu-kbd/state.json"
EMPTY_XML = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xkbConfigRegistry SYSTEM "xkb.dtd">
<xkbConfigRegistry version="1.1">
  <layoutList>
  </layoutList>
</xkbConfigRegistry>
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    if path.is_symlink():
        raise ValueError(f"Refusing to overwrite a symbolic link: {path}")
    return path.read_bytes() if path.exists() else None


def write(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            if path.exists():
                os.fchmod(tmp.fileno(), stat.S_IMODE(path.stat().st_mode))
            tmp.write(data)
            tmp.close()
            os.replace(name, path)
        finally:
            name.unlink(missing_ok=True)


def migrating(state):
    return bool(state["layouts"]) and not state.get("combined")


def layout_ids(state):
    """Recognise explicit variants, family defaults and old standalone layouts."""
    ids = {}
    for code in state["layouts"]:
        layout = LAYOUTS[code]
        ids[layout.family, layout.variant] = code
        ids.setdefault((layout.family, ""), code)
        if migrating(state):
            name = OLD_NAMES[code]
            family, variant = name.rsplit("_", 1)
            ids[name, ""] = ids[family, variant] = code
            ids.setdefault((family, ""), code)
    return ids


def families(codes):
    groups = {}
    for code in codes:
        layout = LAYOUTS[code]
        groups.setdefault(layout.family, []).append(layout)
    return groups


# Keep the sources separable so updating one variant never updates its sibling.
SEPARATOR = b"\n// --- pan-eu-kbd variant ---\n"
HEADER = b'default partial alphanumeric_keys modifier_keys\nxkb_symbols "basic"'


def section_header(layout, default):
    prefix = b"default " if default else b""
    return prefix + b'partial alphanumeric_keys modifier_keys\nxkb_symbols "' + layout.variant.encode() + b'"'


def family_symbols(layouts, data):
    return SEPARATOR.join(data[layout.name].replace(HEADER, section_header(layout, i == 0), 1)
                          for i, layout in enumerate(layouts))


def installed_symbols(layout):
    combined = read(XKB / "symbols" / layout.family) or b""
    for i, section in enumerate(combined.split(SEPARATOR)):
        header = section_header(layout, i == 0)
        if header in section:
            return section.replace(header, HEADER, 1)
    raise ValueError(f"Missing installed variant: {layout.name}")


def registry_entry(layouts):
    first = layouts[0]
    variants = "".join(f"""        <variant>
          <configItem>
            <name>{layout.variant}</name>
            <shortDescription>{layout.short}</shortDescription>
            <description>{layout.title}</description>
          </configItem>
        </variant>
""" for layout in layouts)
    return f"""    <layout>
      <configItem>
        <name>{first.family}</name>
        <shortDescription>{first.short}</shortDescription>
        <description>Pan-European ({first.author})</description>
        <languageList><iso639Id>eng</iso639Id></languageList>
      </configItem>
      <variantList>
{variants}      </variantList>
    </layout>
"""


def legacy_uk():
    # The first manual UK installation used an include-only file and a GTK link.
    # Recognise only the exact original files, never arbitrary user mappings.
    expected = {
        XKB / "symbols/eurokb_uk": "ced1cbfc435f61ed03a6950108d742e808cda397707495b451abf7a8342842bd",
        XKB / "eurokb_uk.XCompose": "a97380241f28ddd564708e4a1e58075c82c101c52abbeff6d0ffabfea9c9bdbf",
        REGISTRY: "bbc51b4619194096b2fa58215e00443a7121408ec577ba175c9ed4abd10ef678",
        HOME / ".XCompose": "2f3c6f6d9b17e18bfb541f8814adad072aa968e51cbb8ddbd5260a1b693460e7",
    }
    return (GTK.is_symlink() and os.readlink(GTK) == "../xkb/eurokb_uk.XCompose"
            and all(digest(read(p) or b"") == h for p, h in expected.items()))


def registry(base, selected):
    text = (base if base is not None else EMPTY_XML.encode()).decode()
    tree = ET.fromstring(text)
    if tree.tag != "xkbConfigRegistry":
        raise ValueError(f"Unexpected XKB registry format: {REGISTRY}")
    existing = {n.text for n in tree.findall("./layoutList/layout/configItem/name")}
    groups = families(selected)
    if existing.intersection(groups):
        raise ValueError(f"Layout already registered outside the installer: {REGISTRY}")
    entries = "".join(registry_entry(group) for group in groups.values())
    if "</layoutList>" in text:
        result = re.sub(r"[ \t]*</layoutList>", entries + "  </layoutList>", text, count=1)
    elif re.search(r"<layoutList\s*/>", text):
        result = re.sub(r"<layoutList\s*/>", "<layoutList>\n" + entries + "  </layoutList>", text, count=1)
    else:
        raise ValueError(f"No layoutList in {REGISTRY}")
    check = ET.fromstring(result)
    if len(check.findall("./layoutList/layout")) != len(tree.findall("./layoutList/layout")) + len(groups):
        raise ValueError(f"Cannot safely extend {REGISTRY}")
    return result.encode()


def compose(base, rules, locale):
    # GTK 3 ignores includes. Inline the fragments even when only one is selected.
    prefix = base if base is not None else (b'include "%L"\n' if locale else b"")
    return prefix + b"\n# BEGIN pan-eu-kbd\n" + rules + b"# END pan-eu-kbd\n"


def load():
    raw = read(STATE)
    if raw is not None:
        state = json.loads(raw)
        if not isinstance(state, dict) or not isinstance(state.get("files"), dict):
            raise ValueError(f"Invalid installer state: {STATE}")
        if not state.get("layouts") or not set(state["layouts"]) <= LAYOUTS.keys():
            raise ValueError(f"Unknown layouts in {STATE}. Use a compatible installer.")
        return state
    if legacy_uk():
        return {"layouts": ["uk"], "legacy": True}
    return {"layouts": []}


def layout_files(code, state=None):
    layout = LAYOUTS[code]
    if state is None:
        source = ROOT / "src" / layout.directory / "Linux"
        data = (source / "symbols" / layout.name).read_bytes()
        rules = (source / "XCompose").read_bytes()
    elif migrating(state):
        data = read(XKB / "symbols" / OLD_NAMES[code])
        rules = read(XKB / (OLD_NAMES[code] + ".XCompose"))
    else:
        data = installed_symbols(layout)
        rules = read(XKB / (layout.name + ".XCompose"))
    if not data or not rules or data.count(HEADER) != 1 or SEPARATOR in data or not rules.endswith(b"\n"):
        raise ValueError(f"Incomplete layout files for {code}")
    return data, rules


def available_updates(installed, state):
    return {code for code in installed if layout_files(code, state) != layout_files(code)}


def plasma_default():
    """Use the system keyboard when Plasma has no explicit layout list."""
    if shutil.which("localectl"):
        result = subprocess.run(["localectl", "status"], capture_output=True, text=True,
                                env={**os.environ, "LC_ALL": "C"})
        layout = re.search(r"X11 Layout:\s*([\w,-]+)", result.stdout)
        variant = re.search(r"X11 Variant:\s*([\w,-]+)", result.stdout)
        if layout:
            return layout[1], variant[1] if variant else ""
    return "", ""


def configure_plasma(state, selected, saved, changes):
    """Edit only Plasma's layout lists, preserving user labels and variants."""
    previous = state.get("plasma")
    if not (previous or PLASMA.exists() or shutil.which("plasmashell")
            or "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()):
        return
    old = set(state["layouts"])
    added = [LAYOUTS[k] for k in selected if k not in old]
    removed = old.difference(selected)
    before = read(PLASMA)
    if previous:
        saved["plasma"] = previous
        if before is None:
            return
        if digest(before) == previous["sha256"] and not selected:
            original = previous["original"]
            changes[PLASMA] = (before, original.encode() if original is not None else None, False)
            return
    if not added and not removed and not migrating(state):
        return
    text = (before or b"").decode()
    match = re.search(r"(?ms)^\[Layout\]\n(.*?)(?=^\[|\Z)", text)
    section = match[1] if match else ""
    fields = dict(re.findall(r"(?m)^(\w+)=(.*)$", section))
    layouts = fields.get("LayoutList", "")
    variants = fields.get("VariantList", "")
    if not layouts:
        if not added:
            return
        layouts, variants = plasma_default()
        if not layouts:
            return  # Do not guess the user's primary keyboard.
    names = layouts.split(",")
    labels = fields.get("DisplayNames", "").split(",")
    variants = variants.split(",")
    rows = []
    ids = layout_ids(state)
    old_labels = {"uk": "EU", "us": "US", "pmdci-uk": "PM"}
    for name, variant, label in zip(names, variants + [""] * len(names), labels + [""] * len(names)):
        code = ids.get((name, variant))
        if code in removed:
            continue
        if code:
            layout = LAYOUTS[code]
            if name == OLD_NAMES[code] and label in ("", old_labels[code]):
                label = layout.short
            name, variant = layout.family, layout.variant
        rows.append((name, variant, label))
    for layout in added:
        if (layout.family, layout.variant) not in {row[:2] for row in rows}:
            rows.append((layout.family, layout.variant, layout.short))
    if len(rows) > 4:
        raise ValueError("Plasma supports four active XKB layouts. Free a slot in Keyboard settings first.")
    if not rows:
        raise ValueError("Add another keyboard in Plasma settings before removing the last layout.")
    if fields.get("Use", "true").lower() == "false" and fields.get("LayoutList") and added:
        raise ValueError("Enable your existing Plasma keyboard layout list before adding layouts.")
    values = dict(zip(("LayoutList", "VariantList", "DisplayNames"),
                      (",".join(column) for column in zip(*rows))))
    if added:
        values["Use"] = "true"
        values["ShowLayoutIndicator"] = "true"
        if "ShowFlag" not in fields:
            values["ShowFlag"] = "false"
    for key, value in values.items():
        if key in fields:
            section = re.sub(f"(?m)^{key}=.*$", lambda _: f"{key}={value}", section)
        else:
            section = section.rstrip("\n") + ("\n" if section else "") + f"{key}={value}\n"
    if match:
        text = text[:match.start(1)] + section + text[match.end(1):]
    else:
        text += ("\n" if text else "") + "[Layout]\n" + section
    after = text.encode()
    if before != after:
        changes[PLASMA] = (before, after, False)
        # Exact restoration is safe only while Plasma's file is unmodified.
        managed = {name for name, _ in ids} | set(families(LAYOUTS))
        if (previous and previous["sha256"] == digest(before or b"")) or (
                not previous and managed.isdisjoint(names)):
            original = previous["original"] if previous else (before.decode() if before is not None else None)
            saved["plasma"] = {"original": original, "sha256": digest(after)}


def plan_gnome(state, selected, install):
    """Migrate existing sources on either desktop, add new ones only on GNOME."""
    old = state["layouts"]
    active = "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    if not migrating(state) and (not active or (set(old) == set(selected) and not install)):
        return None
    try:
        from gi.repository import Gio, GLib
    except ImportError:
        if active and migrating(state):
            raise ValueError("GNOME migration requires Python GObject bindings (PyGObject).")
        return None
    schemas = Gio.SettingsSchemaSource.get_default()
    schema = schemas and schemas.lookup("org.gnome.desktop.input-sources", True)
    if not schema:
        return None
    settings = Gio.Settings.new_full(schema, None, None)
    before = settings.get_value("sources")
    sources = before.unpack()
    if not sources:
        # An empty list means GNOME is using an implicit system keyboard.
        # Avoid replacing it with a custom layout as the only input source.
        return None

    def source(code):
        layout = LAYOUTS[code]
        return ("xkb", f"{layout.family}+{layout.variant}")

    known = {("xkb", name + ("+" + variant if variant else "")): code
             for (name, variant), code in layout_ids(state).items()}
    def translated(entries):
        rows = []
        for row in entries:
            code = known.get(row)
            if code is None:
                rows.append(row)
            elif code in selected and source(code) not in rows:
                rows.append(source(code))
        return rows

    rows = translated(sources)
    for code in selected:
        if active and (code not in old or code in install):
            entry = source(code)
            if entry not in rows:
                rows.append(entry)
    if not rows:
        raise ValueError("Add another input source in GNOME Settings before removing the last keyboard.")
    if rows == sources:
        return None
    if not settings.is_writable("sources"):
        if migrating(state):
            raise ValueError("GNOME input sources are locked. Cannot migrate the layout names.")
        return None

    def activate():
        if settings.get_value("sources") != before:
            raise ValueError("GNOME input sources changed. Run the installer again.")
        target = GLib.Variant("a(ss)", rows)
        settings.delay()
        if migrating(state) and settings.is_writable("mru-sources"):
            recent = settings.get_value("mru-sources").unpack()
            if translated(recent) != recent:
                settings.set_value("mru-sources", GLib.Variant("a(ss)", translated(recent)))
        if not settings.set_value("sources", target):
            raise ValueError("Could not update GNOME input sources.")
        settings.apply()
        Gio.Settings.sync()
        if settings.get_value("sources") != target:
            raise ValueError("GNOME did not save the requested input sources.")

    return activate


def plan(state, selected, updates):
    old = state["layouts"]
    if set(selected) == set(old) and not updates and not migrating(state):
        return {}
    legacy = state.get("legacy", False)
    active = CONFIG / "XCompose"
    if not active.exists():
        active = HOME / ".XCompose"
    if os.environ.get("XCOMPOSEFILE") and Path(os.environ["XCOMPOSEFILE"]) != active:
        raise ValueError("A custom XCOMPOSEFILE is active. No files changed.")
    shared = {"registry": REGISTRY, "compose": active}
    if GTK.exists() or GTK.is_symlink() or "gtk3" in state.get("files", {}):
        shared["gtk3"] = GTK
    if active != HOME / ".XCompose" and "gtk3" not in shared:
        if (HOME / ".XCompose").exists():
            raise ValueError("Both XCompose locations exist. Resolve the GTK 3 configuration first.")
        shared["gtk3"] = GTK
    if legacy and active != HOME / ".XCompose":
        raise ValueError("Unexpected Compose override for manual UK installation.")
    if state.get("compose") and state["compose"] != str(active):
        raise ValueError("The active Compose path has changed. Check " + str(STATE))

    changes = {}
    saved = {"combined": True, "layouts": selected, "compose": str(active), "files": {}}
    previous = state.get("files", {})

    def prepare(key, path, content, owned=False):
        link = legacy and path == GTK
        current = None if link else read(path)
        if legacy and (path in shared.values() or path in (XKB / "eurokb_uk.XCompose", XKB / "symbols/eurokb_uk")):
            base = None
        elif key in previous:
            record = previous[key]
            if current is None or digest(current) != record["sha256"]:
                raise ValueError(f"{path} changed outside the installer. Preserve your edits before retrying. Original data is in {STATE}.")
            base = None if record["original"] is None else record["original"].encode()
        else:
            if owned and current is not None:
                raise ValueError(f"Unmanaged file already exists: {path}")
            base = current
        if content is None:
            target = base
        elif key == "registry":
            target = registry(base, selected)
        elif owned:
            target = content
        else:
            target = compose(base, content, key == "compose")
        if content is not None:
            saved["files"][key] = {"sha256": digest(target), "original": None if base is None else base.decode()}
        if target != current or link:
            changes[path] = (current, target, link)

    fragments = []
    data = {}
    for code, layout in LAYOUTS.items():
        name = layout.name
        key = name + ".XCompose"
        rules = None
        if code in selected:
            keep = code in old and code not in updates
            data[name], rules = layout_files(code, state if keep else None)
            fragments.append(rules)
        if rules or key in previous:
            prepare(key, XKB / key, rules, owned=True)

    groups = families(selected)
    for family in families(LAYOUTS):
        if family in groups or family in previous:
            content = family_symbols(groups[family], data) if family in groups else None
            prepare(family, XKB / "symbols" / family, content, owned=True)

    merged = b"\n".join(fragments)
    for key, path in shared.items():
        prepare(key, path, merged if selected else None)
    configure_plasma(state, selected, saved, changes)
    if migrating(state):
        for code in old:
            name = OLD_NAMES[code]
            prepare(name, XKB / "symbols" / name, None, owned=True)
            prepare(name + ".XCompose", XKB / (name + ".XCompose"), None, owned=True)
        for family in ("eurokb", "pmdci"):
            if family in previous:
                prepare(family, XKB / "symbols" / family, None, owned=True)
    before = read(STATE)
    after = (json.dumps(saved, indent=2) + "\n").encode() if selected else None
    if before != after:
        changes[STATE] = (before, after, False)
    return changes


def apply(changes, activate=None):
    written = []
    try:
        for path, (before, after, link) in changes.items():
            if link:
                if os.readlink(path) != "../xkb/eurokb_uk.XCompose":
                    raise ValueError(f"Link changed: {path}")
            elif read(path) != before:
                raise ValueError(f"File changed: {path}")
            written.append(path)
            write(path, after)
        if activate:
            activate()
    except (Exception, KeyboardInterrupt):
        for path in reversed(written):
            before, _, link = changes[path]
            if link:
                if not path.is_symlink():
                    path.unlink(missing_ok=True)
                    path.symlink_to("../xkb/eurokb_uk.XCompose")
            else:
                write(path, before)
        raise


def action_for(key, installed, chosen, updates):
    if key not in chosen:
        return "Remove" if key in installed else ""
    if key not in installed:
        return "Install"
    return "Update" if key in updates else "Keep"


def credits(width):
    column = max(len(author) for author, _ in CREDITS)
    if column + 3 + max(len(site) for _, site in CREDITS) <= width:
        return "\n".join(f"{author:<{column}} · {site}" for author, site in CREDITS)
    return "\n".join(f"{author}\n{site}" for author, site in CREDITS)


def menu(terminal, output, state):
    installed = state["layouts"]
    # Compare against the local package once, before entering terminal mode.
    available = available_updates(installed, state)
    updates = set()
    colour = not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb"
    keys = list(LAYOUTS)
    cursor = 0
    chosen = set(installed)
    fd = terminal.fileno()
    settings = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        output.write("\033[?1049h\033[?25l")
        while True:
            width = max(1, (os.get_terminal_size(fd).columns or 80) - 3)
            output.write(f"\033[H\033[J\n  \033[1m{TITLE}\033[0m\n")
            output.write(textwrap.indent(credits(width), "  "))
            output.write("\n\n  Linux · Current user\n\n")
            for i, key in enumerate(keys):
                layout = LAYOUTS[key]
                action = action_for(key, installed, chosen, updates)
                mark, colour_code = ACTION_STYLES[action]
                label = f" {layout.author:<7}  {layout.menu_title} "
                if cursor == i:
                    label = f"\033[7m{label}\033[0m"
                pointer = ">" if cursor == i else " "
                start = f"\033[{colour_code}m" if colour and colour_code else ""
                end = "\033[0m" if start else ""
                output.write(f"  {pointer} {start}{mark}{end} {label}")
                if action:
                    output.write(f"  {start}{action}{end}")
                if action == "Keep" and key in available and width >= 60:
                    output.write(" (update available)")
                output.write("\n")
            focused = LAYOUTS[keys[cursor]]
            description = textwrap.fill(focused.description, width=width)
            examples = "     ".join(focused.examples)
            if len(examples) > width:
                examples = "\n".join(focused.examples)
            output.write("\n" + textwrap.indent(description + "\n" + examples, "  ") + "\n")
            if keys[cursor] in available:
                cycle = "Keep → Update → Remove → Keep"
            elif keys[cursor] in installed:
                cycle = "Keep ↔ Remove"
            else:
                cycle = "Select ↔ Deselect"
            output.write(f"\n  {len(chosen)} selected · Space cycles {cycle}\n"
                         "  ↑/↓ Move   A All/none   Enter Review   Q Quit\n")
            output.flush()
            key = os.read(fd, 1)
            if key == b"\x1b":
                for _ in range(2):
                    if select.select([fd], [], [], 0.15)[0]:
                        key += os.read(fd, 1)
            if key in (b"q", b"Q", b"\x1b", b"\x04", b""):
                print("Cancelled. No changes made.")
                return None
            if key in (b"\x1b[A", b"k"):
                cursor = (cursor - 1) % len(keys)
            elif key in (b"\x1b[B", b"j"):
                cursor = (cursor + 1) % len(keys)
            elif key == b" ":
                code = keys[cursor]
                if code in available and code in chosen and code not in updates:
                    updates.add(code)
                else:
                    updates.discard(code)
                    chosen.symmetric_difference_update([code])
            elif key in (b"a", b"A"):
                chosen = set() if len(chosen) == len(keys) else set(keys)
                updates.intersection_update(chosen)
            elif key in (b"\n", b"\r"):
                return [k for k in keys if k in chosen], updates
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, settings)
        output.write("\033[?25h\033[?1049l")
        output.flush()


def main():
    parser = argparse.ArgumentParser(prog="install.sh", description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--install", nargs="+", choices=LAYOUTS, help="add or update layouts")
    mode.add_argument("--remove", nargs="+", choices=LAYOUTS, help="remove selected layouts")
    mode.add_argument("--uninstall", action="store_true", help="remove all installed layouts")
    parser.add_argument("--dry-run", action="store_true", help="show changes without writing")
    parser.add_argument("--yes", "-y", action="store_true", help="skip confirmation")
    args = parser.parse_args()
    if not CONFIG.is_absolute() or not HOME.is_absolute():
        parser.error("XDG_CONFIG_HOME must be absolute")
    state = load()
    old = state["layouts"]
    updates = set()
    if args.install:
        updates = available_updates(set(old).intersection(args.install), state)
        selected = [k for k in LAYOUTS if k in old or k in args.install]
    elif args.remove:
        selected = [k for k in old if k not in args.remove]
    elif args.uninstall:
        selected = []
    else:
        with open("/dev/tty") as terminal, open("/dev/tty", "w", encoding="utf-8") as output:
            result = menu(terminal, output, state)
        if result is None:
            return
        selected, updates = result

    changes = plan(state, selected, updates)
    activate = plan_gnome(state, selected, args.install or updates)
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "unknown")
    print(f"\n{TITLE} · Linux · {desktop} · Current user\n")
    migration = bool(selected) and migrating(state)
    if migration:
        print("Migrate installed layouts to the new Pan-European identifiers.")
        if "GNOME" in desktop.upper():
            print("GNOME may use the system keyboard until you sign out and back in.")
    for key, layout in LAYOUTS.items():
        action = action_for(key, old, selected, updates)
        if not action:
            continue
        print(f"  {action:8} {layout.author} · {layout.menu_title} [{layout.family}({layout.variant})]")
    if not changes and not activate:
        print("No changes needed.")
        return
    print()
    for path, (_, target, _) in changes.items():
        action = "Delete" if target is None else "Update" if path.exists() else "Create"
        print(f"  {action:8} {path}")
    if PLASMA in changes:
        print("\nPlasma’s keyboard layout list will be updated.")
    if activate:
        print("\nGNOME input sources will be updated.")
    if not activate and set(old) - set(selected) and ("KDE" not in desktop.upper() or PLASMA not in changes):
        print("\nRemove these layouts from your desktop keyboard settings before uninstalling them.")
    if args.dry_run:
        print("\nDry run. No files written.")
        return
    if not args.yes:
        with open("/dev/tty") as terminal, open("/dev/tty", "w", encoding="utf-8") as output:
            output.write("\nApply these changes? [y/N] ")
            output.flush()
            if terminal.readline().strip().lower() not in ("y", "yes"):
                print("Cancelled. No changes made.")
                return
    apply(changes, activate)
    print("\nDone.")
    for code in selected:
        print(f"  {LAYOUTS[code].title}")
    if PLASMA in changes:
        print("KDE Plasma keyboard settings updated.")
    if activate:
        print("GNOME input sources updated.")
    if migration:
        print("Sign out and back in to load the renamed layouts.")
    else:
        print("You may need to sign out and back in for changes to take effect.")
    if selected:
        print("If a layout is missing, enable it in your desktop’s keyboard settings.")
    print()
    for author, site in CREDITS:
        print(f"{author} · https://{site}")
    print(REPOSITORY)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Cancelled.")
    except (OSError, ValueError, ET.ParseError, KeyError) as error:
        sys.exit(f"Installer error: {error}")
