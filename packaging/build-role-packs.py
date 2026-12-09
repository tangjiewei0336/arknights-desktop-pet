"""Build independently distributable operator ZIPs for GitHub or manual installation."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from deskpet.animation.role_assets import PACK_REPOSITORY_PATH, PackError, build_role_pack
from deskpet.animation.roster import ROSTER


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build" / PACK_REPOSITORY_PATH,
                        help=f"destination directory (default: build/{PACK_REPOSITORY_PATH})")
    parser.add_argument("--role", action="append", choices=ROSTER, help="operator name; repeat to select several")
    args = parser.parse_args()
    try:
        for name in dict.fromkeys(args.role or ROSTER):
            pack = build_role_pack(name, args.output)
            print(f"{name}  {pack.name}  {pack.stat().st_size / 1024 ** 2:.2f} MiB")
    except (OSError, PackError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
