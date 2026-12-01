"""Build retrospective survey-week weather proxies from NOAA GHCN and HURDAT2."""
import argparse
import calendar
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from collect_noaa_weather import STATIONS

# Approximate coastal population centers; proximity is not a landfall or impact estimate.
COAST = [(25.76,-80.19),(27.95,-82.46),(29.95,-90.07),(29.76,-95.37),
         (30.33,-81.66),(32.78,-79.93),(34.23,-77.94),(36.85,-76.29),
         (38.91,-77.04),(39.95,-75.17),(40.71,-74.01),(42.36,-71.06)]


def km(a, b):
    lat1,lon1,lat2,lon2=map(math.radians,[a[0],a[1],b[0],b[1]])
    h=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 12742*math.asin(min(1, math.sqrt(h)))


def read_ghcn(path):
    data = {}
    with path.open(encoding='ascii') as f:
        for line in f:
            year, month, element = int(line[11:15]), int(line[15:17]), line[17:21]
            if year < 1999 or element not in ('SNOW','PRCP','TMIN'):
                continue
            for day in range(1, calendar.monthrange(year,month)[1]+1):
                cell=line[21+(day-1)*8:21+day*8]
                val=int(cell[:5]); quality=cell[6:7]
                if val != -9999 and quality == ' ':
                    data[(date(year,month,day),element)] = val
    return data


def hurricanes(path):
    daily = defaultdict(dict)
    storm = None
    for line in path.read_text(encoding='ascii').splitlines():
        parts=[x.strip() for x in line.split(',')]
        if parts[0].startswith('AL'):
            storm=parts[0]; continue
        if not storm or len(parts)<7 or not parts[0].isdigit() or parts[3] != 'HU':
            continue
        dt=date(int(parts[0][:4]),int(parts[0][4:6]),int(parts[0][6:8]))
        if dt.year < 1999: continue
        lat=float(parts[4][:-1])*(1 if parts[4][-1]=='N' else -1)
        lon=float(parts[5][:-1])*(1 if parts[5][-1]=='E' else -1)
        if min(km((lat,lon), city) for city in COAST) <= 250:
            daily[dt][storm]=max(daily[dt].get(storm,0),int(parts[6]))
    return daily


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stations',type=Path,required=True)
    p.add_argument('--hurdat',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.output.exists(): raise FileExistsError('Choose a new output file')
    manifest=json.loads((args.stations/'manifest.json').read_text(encoding='utf-8'))
    for item in manifest:
        if hashlib.sha256((args.stations/item['file']).read_bytes()).hexdigest()!=item['sha256']:
            raise ValueError('NOAA source hash mismatch: '+item['file'])
    data={s:read_ghcn(args.stations/(s+'.dly')) for s in STATIONS}
    storms=hurricanes(args.hurdat)
    rows=[]
    for period in pd.period_range('2000-01','2026-09',freq='M'):
        anchor=date(period.year,period.month,12)
        start=anchor-timedelta(days=(anchor.weekday()+1)%7)
        days=[start+timedelta(days=i) for i in range(7)]
        row={'target_month':str(period),'week_start':start.isoformat(),'week_end':days[-1].isoformat()}
        for element,name,scale in [('SNOW','snow_mm',1),('PRCP','precip_mm',10),('TMIN','cold_days',1)]:
            totals=[]
            for station in STATIONS:
                values=[data[station].get((d,element)) for d in days]
                if all(v is not None for v in values):
                    totals.append(sum(v <= -50 for v in values) if element=='TMIN' else sum(values)/scale)
            row[name+'_stations']=len(totals)
            row[name]=sum(totals)/len(totals) if len(totals)>=7 else None
        # Archive ends in 2025; no coverage must stay missing, not zero.
        if period.year<=2025:
            found={}
            for d in days:
                for storm,wind in storms.get(d,{}).items(): found[storm]=max(found.get(storm,0),wind)
            row['near_coast_hurricane_count']=len(found)
            row['near_coast_hurricane_max_wind_knots']=max(found.values(),default=0)
        else:
            row['near_coast_hurricane_count']=None
            row['near_coast_hurricane_max_wind_knots']=None
        rows.append(row)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(rows).to_csv(args.output,index=False)
    print('wrote',len(rows),'months')


if __name__=='__main__': main()
