Built-in brand-aligned ACPI AC+Battery SSDT tables (standard PNP0C0A + ACPI0003, strictly matched to every BIOS `OEM Table ID`):

- `battery-lenovo-LPCN52WW.aml` / `LPCN56WW` / `LPCN59WW` / `LPCN61WW`: `LENOVO` / `<exact BIOS table_id>` / `LPCN`, model `L22C4PC0`, OEM `Sunwoda` (80 Wh / 15.36 V) — auto-attached for `lenovo-legion`.
- `battery-dell.aml`: `DELL  ` / `CBX3    ` / `ASL `, model `DELL 8WRCR`, OEM `SMP` (86 Wh / 11.4 V) — auto-attached for `dell-xps`.
- `battery-asus.aml`: `ALASKA` / `A M I   ` / `AMI `, model `C41N2101`, OEM `ASUSTeK` (90 Wh / 15.4 V) — used when `acpi.auto_battery = true` on `asus-rog`.
- `battery-msi.aml`: `ALASKA` / `A M I   ` / `AMI `, model `BTY-M6M`, OEM `MSI Corp` (99.9 Wh / 15.2 V) — used when `acpi.auto_battery = true` on `msi-mpg`.
- `battery-gigabyte.aml`: `ALASKA` / `A M I   ` / `AMI `, model `GAG-N4A`, OEM `GIGABYTE` (99 Wh / 15.2 V) — used when `acpi.auto_battery = true` on `gigabyte-aorus`.

Custom `.aml` files can also be added here and referenced via `[[plugin]] config.acpi.tables = ["..."]`. Do not place symlinks here.
