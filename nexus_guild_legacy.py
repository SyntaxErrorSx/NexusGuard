"""Local records migrated to the existing per-guild config. No guessing legacy ownership."""
def rows(cfg, kind):
    return cfg.setdefault('legacy_v121', {}).setdefault(kind, [])


def next_id(records):
    return max((int(r.get('id',0)) for r in records),default=0)+1


def find(records, record_id):
    return next((r for r in records if r.get('id')==record_id),None)
