"""Print performance ratios against the original one-worker driver."""
import csv
from collections import defaultdict
from statistics import mean, median
import sys


def summarize(rows):
    timings = defaultdict(dict)
    for r in rows:
        key = (r['group'], r['op'], r['driver'], int(r['workers']))
        if r['image'] not in timings[key]:
            timings[key][r['image']] = {}
        bucket = timings[key][r['image']]
        i = int(r['round'])
        if i in bucket:
            raise ValueError('duplicate sample')
        bucket[i] = r
    stats = {}
    for key, images in timings.items():
        g, op, driver, n = key
        original = timings[g, op, 'original', 1]
        if images.keys() != original.keys():
            raise ValueError('different images')
        for name, samples in images.items():
            if samples.keys() != original[name].keys():
                raise ValueError('different rounds')

        def typical(column):
            return mean(median(int(r[column]) for r in b.values()) for b in images.values())

        stats[key] = (typical('ns') / 1e6, typical('peak_kib') / 1024 if g != 'batch' else None,
                      typical('bytes') if g != 'batch' else None)
    print('| Group | Op | Build | Workers | ms | Speedup | RSS MiB | Output bytes |')
    print('|---|---|---|---:|---:|---:|---:|---:|')
    for (g, op, driver, n), (ms, rss, size) in sorted(stats.items()):
        ratio = stats[g, op, 'original', 1][0] / ms
        memory = f'{rss:.2f}' if rss is not None else '—'
        output = f'{size:,.0f}' if size is not None else '—'
        print(f'| {g} | {op} | {driver} | {n} | {ms:.3f} | {ratio:.2f}× | {memory} | {output} |')


if __name__ == '__main__':
    import gzip

    opener = gzip.open if sys.argv[1].endswith('.gz') else open
    with opener(sys.argv[1], 'rt', newline='') as f:
        summarize(csv.DictReader(f))
