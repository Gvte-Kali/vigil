"""Generate fictional Vigil reports. Run from the repository with python -m scripts.pdf.demo_reports."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageDraw

from scripts.pdf import vigil_pdf
from vigil.antivirus_reports import scan_summary


def build_demos(output, file_count):
    output.mkdir(parents=True, exist_ok=True)
    date = "2026-12-02T10:15:00+01:00"
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        logo = root / "entity.png"
        image = Image.new("RGB", (148, 54), "#eaf3f3")
        draw = ImageDraw.Draw(image)
        draw.rectangle((4, 4, 144, 50), outline="#126575", width=2)
        draw.text((20, 20), "LAB VIGIL", fill="#232e37")
        image.save(logo)
        config = {"entity_name": "Laboratoire Atlas", "establishment": "Analyse numérique",
                  "address": "24, rue des Tilleuls", "email": "atlas@example.org",
                  "logo_path": str(logo)}
        dirs = ["Archives/Ωμέγα/été", r"Archives/Sauvegarde\2026", "Media/Rapports/pièces"]
        files = [{"path": f"{dirs[index % 3]}/" + ("document-" * 19 if index % 8 == 0 else "")
                  + f"pièce-{index:03d}.jpg", "mime": "application/x-dosexec",
                  "size": 768 + index, "sha256": f"{index:064x}", "mtime": date}
                 for index in range(file_count)]
        mismatch = [{"path": item["path"], "extension": "jpg", "mime_type": item["mime"],
                     "expected_format": "image/jpeg"} for item in files]
        payload = {"date": date, "total_files": file_count, "mime_stats": {"application/x-dosexec": file_count},
                   "mismatch_count": file_count, "mismatch_files": mismatch,
                   "dir_stats": [{"dir": folder, "count": sum(f["path"].startswith(folder + "/") for f in files)}
                                 for folder in dirs]}
        census = root / "census.json"
        census.write_text(json.dumps(payload), encoding="utf-8")
        sample = root / "sample.json"
        large_files = [dict(item, size=512 * 1024 * 1024 + index)
                       for index, item in enumerate(files[:8])]
        sample.write_text(json.dumps({"date": date, "files": large_files,
                                      "total_files": file_count, "bigfile_count": len(large_files),
                                      "types": {"application/x-dosexec": len(large_files)}}),
                          encoding="utf-8")
        custody = root / "custody.jsonl"
        events = [{"timestamp": date, "user": "Camille Test", "action": action,
                   "status": "ok", "message": "/investigation/Atlas"}
                  for action in ("Mount RO", "Census", "Unmount")]
        custody.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
        run = root / "scan"
        run.mkdir()
        log = run / "clamav_Atlas_20261202_101500.log"
        log.write_text(f'/investigation/{files[0]["path"]}: Demo.Signature FOUND\n'
                       '----------- SCAN SUMMARY -----------\n'
                       f'Scanned files: {file_count}\nInfected files: 1\nEngine version: 1.4.3\n',
                       encoding="utf-8")
        (run / "support.txt").write_text(
            '/dev/sdz1 ext4 ro,nosuid,nodev,noexec /investigation/Atlas\n'
            'MODEL="Atlas test medium" SERIAL="DEMO-026" SIZE="4 GiB"\n', encoding="utf-8")
        (run / "scan-coverage.tsv").write_text(f"{file_count} 1\n", encoding="utf-8")
        (run / "scan-enrichment.json").write_text(json.dumps({
            "profile": "standard", "coverage": "partial", "engines": {"yara": "ok"},
            "findings": [{"tool": "yara", "path": "/investigation/" + item["path"], "severity": "suspicious",
                          "code": f"Demo_Audit_{index:03d}", "detail": "Synthetic match for layout verification"}
                         for index, item in enumerate(files)],
            "yara_matches": [{"path": "/investigation/" + files[0]["path"], "rule": "Demo_Audit_000",
                              "collection": "fixture", "qualification_reason": "synthetic finding", "format": "PE"}],
        }), encoding="utf-8")
        summary = scan_summary(run, 0, 0, requires_triage=False)
        summary["report_name"] = "Démonstration_Atlas.pdf"
        for language in ("fr", "en"):
            with patch.dict("os.environ", {"VIGIL_LANG": language}):
                folder = output / language
                folder.mkdir(exist_ok=True)
                vigil_pdf.build_antivirus_report(folder / "antivirus.pdf", run, summary, date,
                                                "Camille Test", "ATLAS-026", sys_config=config)
                result = vigil_pdf.build_report("census", census, "Camille Test", "ATLAS-026", folder, config)
                Path(result).replace(folder / "census.pdf")
                kinds = [("census", census, "ok"), ("bigfiles", sample, "ok"),
                         ("clamav", str(log), "ok"), ("custody", custody, "ok")]
                result = vigil_pdf.build_multi_report(kinds, "Camille Test", "ATLAS-026", folder, config,
                                                      fname_prefix="Démonstration Atlas")
                Path(result).replace(folder / "multi.pdf")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--files", type=int, default=80)
    args = parser.parse_args()
    if args.files < 1:
        parser.error("--files must be positive")
    build_demos(args.output, args.files)


if __name__ == "__main__":
    main()
