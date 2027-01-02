"""Download the day's package produced by GitHub Actions into output/carousels/.

    python scripts/fetch_today.py            # latest successful run
    python scripts/fetch_today.py 2026-08-23 # a specific day

What you get, same layout as a local run:
    output/carousels/carousel_<data>/video.mp4      -> TikTok, LinkedIn (pagina)
                                  /linkedin.jpg     -> LinkedIn (perfil), imagem
                                  /linkedin.txt     -> LinkedIn (perfil), texto + link p/ 1o comentario
                                  /slide_1..5.jpg + carousel.txt (se quiser postar os slides)
    output/campanha/<semana>/<NN_data_item>/        -> pacote do Radar de precos (campanha),
                                  /video.mp4, slide_1..6.jpg, post_unico.jpg
                                  /tiktok.txt, instagram_*.txt, facebook.txt, linkedin*.txt
    output/explica/<data_item>/     -> Radar explica (semanal): video.mp4 + textos
    Campanha e semanal: baixa TODO pacote ainda nao baixado (ultimos 14 dias),
    mesmo de dias em que o script nao rodou, e lista os novos no fim.
Needs the GitHub CLI logged in (`gh auth status`).
"""
from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = "dwoloszin/bemnamosca-channel"
ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "output"


def main() -> int:
    day = sys.argv[1] if len(sys.argv) > 1 else None
    rc = daily(day)
    campaign(day)
    return rc


def campaign(day: str | None) -> int:
    """Campaign and weekly ("Radar explica") packages NOT YET DOWNLOADED.

    Those videos are made a few times a week and go to YouTube/Instagram by
    themselves; TikTok and LinkedIn are posted by hand. So every run checks
    all campaign-workflow runs still holding an artifact (14 days) and brings
    any package that is not on this computer yet — even if it was made days
    ago and the script was not run that day. Runs already checked are
    remembered in output/fetch_estado.json.
    """
    import shutil
    from datetime import datetime, timedelta, timezone
    out = subprocess.run(
        ["gh", "run", "list", "--repo", REPO, "--workflow", "campaign", "--limit", "100",
         "--json", "databaseId,conclusion,createdAt,event"],
        capture_output=True, text=True)
    if out.returncode != 0:
        print("campanha: nao consegui listar as execucoes (gh auth status?)")
        return 1
    state_f = DEST / "fetch_estado.json"
    try:
        state = json.loads(state_f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        state = {}
    seen = set(state.get("campanha_vistos", []))
    limit = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
    runs = [r for r in json.loads(out.stdout) if r["conclusion"] == "success"]
    if day:
        todo = [r for r in runs if r["createdAt"].startswith(day)]          # asked: fetch again
    else:
        todo = [r for r in runs if r["createdAt"] >= limit and r["databaseId"] not in seen]
    tmp = DEST / "_artifact_campanha"
    new: list[tuple[str, Path]] = []
    for run in sorted(todo, key=lambda r: r["createdAt"]):
        rid = run["databaseId"]
        q = subprocess.run(["gh", "api", f"repos/{REPO}/actions/runs/{rid}/artifacts",
                            "--jq", "[.artifacts[].size_in_bytes] | add // 0"],
                           capture_output=True, text=True)
        if q.returncode == 0 and q.stdout.strip().isdigit() and int(q.stdout.strip()) < 1_000_000:
            seen.add(rid)                              # log only: no video that run
            continue
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["gh", "run", "download", str(rid), "--repo", REPO, "--dir", str(tmp)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            continue                                   # try again next time
        pkgs = [(p.parent, DEST / "campanha" / p.parent.parent.name / p.parent.name)
                for p in tmp.glob("campanha-*/campanha/*/*/video.mp4")]
        pkgs += [(p.parent, DEST / "explica" / p.parent.name)
                 for p in tmp.glob("campanha-*/explica/*/video.mp4")]
        for src, target in pkgs:
            fresh = not (target / "video.mp4").exists()
            target.mkdir(parents=True, exist_ok=True)
            for f in src.iterdir():
                if f.is_file():
                    shutil.copyfile(f, target / f.name)
            if fresh or day:
                new.append((run["createdAt"][:10], target))
        seen.add(rid)
        shutil.rmtree(tmp, ignore_errors=True)
    state["campanha_vistos"] = sorted(seen)[-300:]
    state_f.write_text(json.dumps(state, indent=1), encoding="utf-8")
    if not new:
        print("campanha/semanal: nenhum video novo para baixar")
        return 0
    print()
    print(f"*** {len(new)} VIDEO(S) NOVO(S) para postar no TikTok/LinkedIn ***")
    for when, target in new:
        kind = "semanal (Radar explica)" if target.parent.name == "explica" else "campanha"
        print(f"  {when}  {kind}: {target}")
        print("           " + "  ".join(sorted(f.name for f in target.iterdir() if f.is_file())))
    return 0


def daily(day: str | None) -> int:
    out = subprocess.run(
        ["gh", "run", "list", "--repo", REPO, "--workflow", "daily", "--limit", "20",
         "--json", "databaseId,conclusion,createdAt,event"],
        capture_output=True, text=True, check=True).stdout
    runs = [r for r in json.loads(out) if r["conclusion"] == "success"]
    if day:
        runs = [r for r in runs if r["createdAt"].startswith(day)]
    if not runs:
        print("nenhuma execucao bem-sucedida" + (f" em {day}" if day else ""))
        return 1
    # Several windows run per morning; only one of them builds the package,
    # the others exit with "already ran today". Walk the successful runs of
    # the day, newest first, until one carries a carousel.
    import shutil
    tmp = DEST / "_artifact"
    pkgs: list[Path] = []
    for run in runs:
        rid = run["databaseId"]
        print(f"execucao {rid} ({run['createdAt'][:16].replace('T', ' ')} UTC, {run['event']})", end=" ")
        # Cheap pre-check: in a late-cron day the retries come FIRST in this
        # newest-first walk, and each used to be a full download just to learn
        # it only carried the log. The artifact listing already tells the
        # size — a log-only artifact is a few KB, a package with video >10MB.
        q = subprocess.run(["gh", "api", f"repos/{REPO}/actions/runs/{rid}/artifacts",
                            "--jq", "[.artifacts[].size_in_bytes] | add // 0"],
                           capture_output=True, text=True)
        if q.returncode == 0 and q.stdout.strip().isdigit() and int(q.stdout.strip()) < 1_000_000:
            print(f"— sem pacote (artefato de {int(q.stdout.strip()) // 1024} KB, so log)")
            continue
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["gh", "run", "download", str(rid), "--repo", REPO, "--dir", str(tmp)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("— sem artefato"); continue
        pkgs = sorted(tmp.glob("pacote-*/carousels/carousel_*"))
        if not pkgs:
            for z in tmp.glob("**/*.zip"):
                zipfile.ZipFile(z).extractall(z.parent)
            pkgs = sorted(tmp.glob("**/carousels/carousel_*"))
        if pkgs:
            print("— pacote encontrado"); break
        print("— sem pacote (execucao sem carrossel)")
        if not day:
            # without an explicit day, never walk past the day of the newest run
            if run["createdAt"][:10] != runs[0]["createdAt"][:10]:
                break
    if not pkgs:
        print("nenhuma execucao com pacote" + (f" em {day}" if day else " hoje"))
        return 1
    # promos prepared that day (captioned final cut + texts) travel too
    for pr in tmp.glob("**/promos/*"):
        dest = DEST / "promos" / pr.name; dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pr, dest); print(f"-> {dest}")
    for pkg in pkgs:
        target = DEST / "carousels" / pkg.name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(pkg, target)
        files = sorted(p.name for p in target.iterdir())
        print(f"-> {target}")
        print("   " + "  ".join(files))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
