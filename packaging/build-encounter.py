"""Compatibility entry point for the separately maintained Windows companion."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/encounter"
DIST = ROOT / "dist"
PROJECT = Path(os.environ.get("DESKPET_ENCOUNTER_PROJECT", ROOT.parent / "Deskpet-Encounter")).resolve()


def with_pet(folder):
    """Create an isolated desktop preview without replacing the normal release."""
    sys.path.insert(0, str(ROOT))
    from deskpet.animation.rig import library_path

    library_path()
    with tempfile.TemporaryDirectory(dir=BUILD) as staging:
        subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm",
                        "--distpath", staging, "--workpath", str(BUILD / "pyinstaller"),
                        "packaging/desktop-pet.spec"], cwd=ROOT, check=True)
        pet = Path(staging) / "ArknightsDesktopPet"
        shutil.copytree(folder, pet / "Encounter")
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        subprocess.run([str(pet / "ArknightsDesktopPet.exe"), "--check-assets"], cwd=pet,
                       env=env, check=True, timeout=160, creationflags=subprocess.CREATE_NO_WINDOW)
        target = DIST / "ArknightsDesktopPet-Encounter"
        shutil.copytree(pet, target, dirs_exist_ok=True)
        print(target / "ArknightsDesktopPet.exe")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-pet", action="store_true", help="Also build the desktop preview")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--no-zip", action="store_true")
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("For macOS build the standalone DeskpetEncounter.app in Deskpet-Encounter.")
    entry = PROJECT / "packaging/build-encounter.py"
    if not entry.is_file() or entry.resolve() == Path(__file__).resolve():
        raise SystemExit("Check out Deskpet-Encounter beside this repository, or set DESKPET_ENCOUNTER_PROJECT.")
    env = os.environ.copy()
    for key, rel in [("DESKPET_ENCOUNTER_MODELS","output/community/endfield"),
                     ("DESKPET_ENCOUNTER_VOICES","output/community/endfield-voices"),
                     ("DESKPET_MOCAP_MODELS","build/mocap-models")]:
        env[key] = str(Path(env.get(key, ROOT/rel)).resolve())
    options = (["--quick"] if args.quick else []) + (["--no-zip"] if args.no_zip else [])
    subprocess.run([sys.executable, str(entry), *options], env=env, check=True, cwd=PROJECT)
    BUILD.mkdir(parents=True, exist_ok=True)
    folder = DIST / "Encounter"
    shutil.copytree(PROJECT/"dist/Encounter", folder, dirs_exist_ok=True)
    if not args.no_zip:
        shutil.copy2(PROJECT/"dist/Deskpet-Encounter-Windows-x64.zip", DIST)
    if args.with_pet:
        with_pet(folder)


if __name__ == "__main__":
    main()
