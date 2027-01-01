"""Check Linux key events against PMDCI macOS and the DOXdesk simulators."""

import argparse
import ast
import ctypes as c
import os
import subprocess
import tempfile
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / "src"
lib = c.CDLL("libxkbcommon.so.0")
P, S, U = c.c_void_p, c.c_char_p, c.c_uint


def bind(name, result, *args):
    func = getattr(lib, "xkb_" + name)
    func.restype = result
    func.argtypes = args
    return func


new_context = bind("context_new", P, U)
append_path = bind("context_include_path_append", c.c_int, P, S)
new_keymap = bind("keymap_new_from_names", P, P, P, U)
new_state = bind("state_new", P, P)
update = bind("state_update_key", U, P, U, U)
symbol = bind("state_key_get_one_sym", U, P, U)
codepoint = bind("keysym_to_utf32", U, U)
new_table = bind("compose_table_new_from_buffer", P, P, S, c.c_size_t, S, U, U)
new_compose = bind("compose_state_new", P, P, U)
feed = bind("compose_state_feed", U, P, U)
status = bind("compose_state_get_status", U, P)
utf8 = bind("compose_state_get_utf8", c.c_int, P, S, c.c_size_t)
reset = bind("compose_state_reset", None, P)


def require(value):
    if not value:
        raise RuntimeError("Could not load XKB or Compose data")
    return value


def doxdesk_reference(archive, country):
    # Read the object literal as data. No JavaScript or Windows code is run.
    js = archive.read(f"docfiles/eurokb{country}.js").decode()
    layout = ast.literal_eval(js.split("=", 1)[1].split("\n}", 1)[0].strip() + "\n}")
    klc = archive.read(f"{country}/eurokb{country}.klc").decode("utf-16")
    scans = {}
    for line in klc.split("LAYOUT", 1)[1].split("DEADKEY", 1)[0].splitlines():
        fields = line.partition("//")[0].split()
        if len(fields) == 8:
            # For these PC keys the XKB evdev code is the set 1 scan code + 8.
            scans[fields[1]] = int(fields[0], 16) + 8

    return layout, scans


def pmdci_reference():
    """Translate the saved macOS PC layout into the simulator's four-level rows."""
    source = next((ROOT / "PMDCI_eurokb/UK/macOS").glob("*.keylayout"))
    # ElementTree only supports XML 1.0. Discard XML 1.1 control characters
    # on non-printing keys before reading the four printable layers.
    xml = ET.fromstring(re.sub(r"&#x00[01][0-9A-Fa-f];", "", source.read_text()))
    actions = {a.get("id"): a for a in xml.find("actions")}
    dead = {a.get("state"): a.get("output") for a in xml.find("terminators")}
    # Apple virtual key codes in PC scan order, including the ISO key.
    rows = {
        2: [18, 19, 20, 21, 23, 22, 26, 28, 25, 29, 27, 24],
        16: [12, 13, 14, 15, 17, 16, 32, 34, 31, 35, 33, 30],
        30: [0, 1, 2, 3, 5, 4, 38, 40, 37, 41, 39, 50],
        43: [42, 6, 7, 8, 9, 11, 45, 46, 43, 47, 44],
        57: [49], 86: [10],
    }
    scans = {key: start + i + 8 for start, row in rows.items() for i, key in enumerate(row)}
    layout = {char: {} for char in ["", *dead.values()]}
    for key in scans:
        chars, flags = "", ""
        for mod, layer in enumerate((0, 2, 5, 7)):
            button = xml.find(f".//keyMap[@index='{layer}']/key[@code='{key}']")
            action = actions.get(button.get("action"))
            plain = button if action is None else action.find("when[@state='none']")
            starter = plain.get("next")
            chars += dead[starter] if starter else plain.get("output")
            flags += "@" if starter else " "
            if action is not None:
                for when in action:
                    if when.get("state") == "none":
                        continue
                    table = layout[dead[when.get("state")]]
                    table.setdefault(key, ["\n"] * 4)[mod] = when.get("output")
        layout[""][key] = chars + flags
    return layout, scans


def check(name, reference, ctx, compose, *, installed=False):
    layout, scans = reference
    family, variant = name.rsplit("_", 1) if installed else (name, "")
    names = (S * 5)(None, b"pc105", family.encode(), variant.encode(), None)
    state = require(new_state(require(new_keymap(ctx, names, 0))))
    strokes, starters = {}, {}
    for mod in range(4):
        update(state, 50, mod & 1)  # left Shift
        update(state, 108, mod >> 1)  # right Alt
        for key, row in layout[""].items():
            sym = symbol(state, scans[key])
            strokes[key, mod] = sym
            if row[mod + 4] == "@":
                starters[row[mod]] = sym
            elif row[mod] == "\n":
                assert sym == 0xFFFFFF, (key, mod, "expected VoidSymbol")
            else:
                assert codepoint(sym) == ord(row[mod]), (key, mod, row[mod], sym)
    assert starters.keys() == layout.keys() - {""}

    buf = c.create_string_buffer(64)
    count = 0
    for dead, first in starters.items():
        for key, row in layout[dead].items():
            for mod, expected in enumerate(row[:4]):
                if expected == "\n":
                    continue
                reset(compose)
                feed(compose, first)
                assert status(compose) == 1, (dead, "expected composing")
                feed(compose, strokes[key, mod])
                assert status(compose) == 2, (dead, key, mod, "expected composed")
                utf8(compose, buf, len(buf))
                assert buf.value.decode() == expected, (dead, key, mod, expected, buf.value)
                count += 1
    if name == "paneu_pmdci_uk":
        assert count == 2003 and len(starters) == 87
        # macOS emits the prefix and ordinary key separately for unmatched
        # sequences. Linux Compose needs explicit rules to retain both.
        for prefix in ("'", '"', "^", "~", "`"):
            for key, row in layout[""].items():
                for mod in (0, 1):
                    if row[mod + 4] == "@" or layout[prefix].get(key, "\n\n")[mod] != "\n":
                        continue
                    reset(compose)
                    feed(compose, starters[prefix])
                    feed(compose, strokes[key, mod])
                    assert status(compose) == 2, (prefix, row[mod])
                    utf8(compose, buf, len(buf))
                    assert buf.value.decode() == prefix + row[mod], (prefix, row[mod], buf.value)
    print(f"{name} passed {len(strokes)} key levels and {count} sequences")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", help="also check DOXdesk against eurokb-0.7.zip")
    args = parser.parse_args()
    context = require(new_context(0))
    rules = b'include "%L"\n'
    for variant in ("DOXdesk_eurokb/UK", "DOXdesk_eurokb/US", "PMDCI_eurokb/UK"):
        path = ROOT / variant / "Linux"
        require(append_path(context, bytes(path)))
        rules += f'include "{path}/XCompose"\n'.encode()
    table = require(new_table(context, rules, len(rules), b"en_US.UTF-8", 1, 0))
    layouts = {"paneu_pmdci_uk": pmdci_reference()}
    if args.archive:
        with ZipFile(args.archive) as source:
            for variant in ("uk", "us"):
                layouts["paneu_doxdesk_" + variant] = doxdesk_reference(source, variant)
    for name, reference in layouts.items():
        check(name, reference, context, require(new_compose(table, 0)))

    # Exercise the actual installed family files, including the non-default US map.
    with tempfile.TemporaryDirectory() as home:
        config = Path(home) / ".config"
        os.environ.update(HOME=home, XDG_CONFIG_HOME=str(config), XDG_CURRENT_DESKTOP="",
                          GSETTINGS_BACKEND="keyfile")
        os.environ.pop("XCOMPOSEFILE", None)
        subprocess.run(["bash", str(ROOT.parent / "install.sh"), "--install", "uk", "us",
                        "pmdci-uk", "-y"], check=True, stdout=subprocess.DEVNULL)
        context = require(new_context(0))
        rules = (Path(home) / ".XCompose").read_bytes()
        table = require(new_table(context, rules, len(rules), b"en_US.UTF-8", 1, 0))
        print("Installed families:")
        for name, reference in layouts.items():
            check(name, reference, context, require(new_compose(table, 0)), installed=True)
