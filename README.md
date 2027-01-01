# Pan-European Keyboard Layouts

A collection of multilingual keyboard layouts for **Windows, macOS and Linux**. Each layout provides access to accented Latin letters, Greek characters, phonetic symbols and extended punctuation without switching keyboards.

- **DOXdesk** — [And Clover](https://www.doxdesk.com/) created the original British ISO and US ANSI layouts (eurokb 0.7). Both use postfix accent entry.
- **PMDCI** — [Pedro Innecco](https://pedroinnecco.com/) extended the British ISO layout with prefix accent entry, additional symbols and new diacritic combinations while retaining postfix entry.

## Platform support

| Layout | Windows | macOS | Linux |
| --- | --- | --- | --- |
| DOXdesk UK | [KLC](src/DOXdesk_eurokb/UK/Windows/) | [Keylayout](src/DOXdesk_eurokb/UK/macOS/) | [XKB + Compose](src/DOXdesk_eurokb/UK/Linux/) |
| DOXdesk US | [KLC](src/DOXdesk_eurokb/US/Windows/) | [Keylayout](src/DOXdesk_eurokb/US/macOS/) | [XKB + Compose](src/DOXdesk_eurokb/US/Linux/) |
| PMDCI UK | [KLC](src/PMDCI_eurokb/UK/Windows/) | [Keylayout](src/PMDCI_eurokb/UK/macOS/) | [XKB + Compose](src/PMDCI_eurokb/UK/Linux/) |

## Accent entry

Both layout families support **postfix** accents (letter first). PMDCI UK also supports **prefix** accents (accent first), as in US International.

| Method | To type **á** |
| --- | --- |
| Postfix | `AltGr+A` then `]` |
| Prefix | `'` then `a` |

On PMDCI UK, press `'` then Space for a literal apostrophe. Explore the original mappings in the DOXdesk [UK simulator](https://www.doxdesk.com/file/software/win/v/eurokb-0.7/readme-uk.html) or [US simulator](https://www.doxdesk.com/file/software/win/v/eurokb-0.7/readme-us.html).

## Installation

### Windows

The repository includes editable `.klc` sources only. Use Microsoft Keyboard Layout Creator or [KbdEdit](https://www.kbdedit.com/manual/file_import_klc_file.html) to build and install a layout. The sources also allow builds for Windows on Arm, which the [original DOXdesk installers](https://www.doxdesk.com/software/win/eurokb.html) do not support.

### macOS

Install the `.keylayout` file for your PC keyboard manually.

### Linux

Run the interactive installer to install, update or remove layouts for your account. It requires Bash and Python 3.9 or later and runs without `sudo`.

```bash
curl -fsSL https://raw.githubusercontent.com/pmdci/pan-eu-kbd/main/install.sh | bash
```

From a local copy of the repository, run the installer offline.

```bash
bash install.sh
```

If a layout is missing, sign out and back in, then check your desktop’s keyboard settings. Look for **Pan-European (DOXdesk)** or **Pan-European (PMDCI)**.

The installer adds layouts to the keyboard switcher in KDE Plasma and to Input Sources in an active GNOME session when available. In GNOME, look under **Other**. In Plasma, you can customise the **EU** indicator in **System Settings → Keyboard → Layouts**.

## Credits and licensing

- **[And Clover](https://www.doxdesk.com/) (DOXdesk)** — Original eurokb UK and US layouts, © 2008 DOXdesk. The [release page](https://www.doxdesk.com/software/win/eurokb.html) specifies a “new-BSD-style” licence.
- **[Pedro Innecco](https://pedroinnecco.com/)** — PMDCI UK layout, macOS and Linux ports of the original layouts, and project tools, © 2023–2026 Pedro Innecco. Licensed under the [BSD 3-Clause License](LICENSE).
