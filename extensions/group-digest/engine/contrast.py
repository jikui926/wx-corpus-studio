"""Conservative checks over all background pixels under each text run.
Invalid and clipped probes fail; no mode-neighbour or percentile filtering.
"""
import math
import re
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
import numpy as np
from PIL import Image
from colors import hex_to_rgb, grade


def parse_css_color(s):
    s = (s or '').strip()
    if s.startswith('#'):
        return hex_to_rgb(s), 1.0
    m = re.fullmatch(r'rgba?\(([^)]+)\)', s)
    if not m:
        raise ValueError('unsupported_text_color')
    parts = re.split(r'[, /]+', m.group(1).strip())
    if len(parts) not in (3, 4):
        raise ValueError('invalid_text_color')
    rgb = tuple(float(x.rstrip('%')) * (2.55 if '%' in x else 1) for x in parts[:3])
    a = float(parts[3].rstrip('%')) / (100 if '%' in parts[3] else 1) if len(parts) == 4 else 1
    return rgb, a


def _lum_map(arr):
    c = np.asarray(arr, dtype=float) / 255
    lin = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    return lin[..., 0] * .2126 + lin[..., 1] * .7152 + lin[..., 2] * .0722


def analyze(bg_png, probes, scale=2):
    with Image.open(bg_png) as im:
        arr = np.asarray(im.convert('RGB'))
    height, width = arr.shape[:2]
    results = []
    if not probes:
        return [dict(k='coverage',text='未取得任何文字探针',fs=0,fw='400',fg='',ratio=0,
                     need=4.5,**{'pass':False},reason='empty_probes')]
    for p in probes:
        need, _ = grade(0, p['fs'], str(p['fw']) in ('700','800','900','bold'))
        row = dict(k=p['k'],text=p['t'],fs=p['fs'],fw=p['fw'],fg=p['c'],
                   ratio=0,need=need,**{'pass':False})
        x0,y0 = math.floor(p['x']*scale),math.floor(p['y']*scale)
        x1,y1 = math.ceil((p['x']+p['w'])*scale),math.ceil((p['y']+p['h'])*scale)
        if p.get('clipped') or x0 < 0 or y0 < 0 or x1 > width or y1 > height or x1 <= x0 or y1 <= y0:
            row['reason'] = 'clipped_or_out_of_canvas'
            results.append(row)
            continue
        try:
            rgb, alpha = parse_css_color(p['c'])
            if p.get('opacity',1) != 1:
                raise ValueError('unsupported_group_opacity')
            crop = arr[y0:y1,x0:x1].astype(float)
            fg = np.asarray(rgb) * alpha + crop * (1-alpha)
            a,b = _lum_map(fg),_lum_map(crop)
            ratios = (np.maximum(a,b)+.05)/(np.minimum(a,b)+.05)
            idx = np.unravel_index(np.argmin(ratios), ratios.shape)
            value = float(ratios[idx])
            row.update(ratio=round(value,4),bg_worst='#%02X%02X%02X'%tuple(crop[idx].astype(int)),
                       **{'pass':value >= need},reason='ok' if value >= need else 'low_contrast')
        except (ValueError,TypeError) as e:
            row['reason'] = str(e)
        results.append(row)
    return results


def summarize(results):
    fails = [r for r in results if not r['pass']]
    return dict(total=len(results),fails=fails,**{'pass':len(results)-len(fails)},
                min=min(results,key=lambda r:r['ratio']/r['need']) if results else None)


def report_text(name, results):
    s=summarize(results)
    lines=['【%s】文字片段 %d，达标 %d，不达标 %d'%(name,s['total'],s['pass'],len(s['fails']))]
    for r in s['fails'][:20]:
        lines.append('  %s: %.2f / %.1f (%s)'%(r['k'],r['ratio'],r['need'],r.get('reason','')))
    if s['min']:
        r=s['min'];lines.append('  最低 %.2f / %.1f (%s)'%(r['ratio'],r['need'],r['k']))
    return chr(10).join(lines)
