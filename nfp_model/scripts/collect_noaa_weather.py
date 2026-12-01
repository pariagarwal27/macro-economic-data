"""Download a fixed set of NOAA daily station histories and metadata for research."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

STATIONS = ['USW00094728', 'USW00014739', 'USW00094846', 'USW00013743',
            'USW00013739', 'USW00094847', 'USW00003017', 'USW00014922',
            'USW00013874', 'USW00024233']
ROOT = 'https://www.ncei.noaa.gov/pub/data/ghcn/daily/'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Choose a new output directory')
    args.output.mkdir(parents=True)
    manifest = []
    for name in ['ghcnd-stations.txt'] + [f'all/{s}.dly' for s in STATIONS]:
        url = ROOT + name
        with urlopen(Request(url, headers={'User-Agent': 'NFP-weather-research/1.0'}), timeout=90) as response:
            blob = response.read()
        path = args.output / Path(name).name
        path.write_bytes(blob)
        manifest.append({'file': path.name, 'url': url, 'sha256': hashlib.sha256(blob).hexdigest(),
                         'bytes': len(blob), 'captured_at': datetime.now(timezone.utc).isoformat()})
        print(path.name, len(blob), flush=True)
    (args.output/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
