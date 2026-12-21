#!/usr/bin/env python3
"""One-time, development-only inventory import. Default: database dry run (rollback).
Run from the project root with the backend virtualenv active. Stop Uvicorn first.
Use --check-package for offline mapping, --stage-media to copy verified files,
and --apply only after reviewing the database dry-run output.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
import uuid

DEV_DB = 'purchasing_inventory_dev'
PREFIX = 'official_2026'
MEDIA_ROOT = Path.home() / 'purchasing-assistant-dev/inventory_media'
MIGRATION_ROOT = Path.home() / 'inventory-migration-2026'
EXPECTED_OLD = {
    'events.cart_items': 2, 'events.event_activity': 58,
    'events.event_items': 6, 'events.pull_sheet_items': 11,
    'events.pull_sheets': 5, 'events.events': 5,
    'inventory.inventory_photos': 319,
    'inventory.inventory_item_categories': 424,
    'inventory.inventory_items': 351, 'inventory.categories': 22,
}
NEW_TABLES = [
    'inventory_import_batches', 'product_families', 'inventory_pricing',
    'media_assets', 'media_source_mappings', 'media_associations',
    'media_asset_links', 'seasons', 'inventory_item_seasons',
    'inventory_audit_history',
]
PUBLIC_TABLES = {'conversations', 'messages', 'purchase_accounting_checks',
    'purchase_accounting_history', 'purchase_evidence', 'purchase_requests',
    'purchase_review_history', 'purchase_review_notes', 'sessions', 'users'}
EXPECTED_SUMMARY = {
    'inventory_candidates': 672, 'rental_configurations': 10,
    'product_families': 9, 'categories': 69, 'category_associations': 931,
    'pricing_candidates': 755, 'source_rows_preserved': 813,
    'source_cells_preserved': 2733, 'source_hyperlinks_preserved': 588,
    'source_reference_occurrences': 595, 'media_associations': 590,
    'source_drive_assets': 594, 'unique_storage_objects': 593,
    'organized_bytes': 637846627, 'media_bytes_verified_this_run': 593,
    'proposed_asset_links': 641, 'provisional_display_photo_links': 423,
    'review_only_asset_links': 218, 'media_associations_without_local_asset': 32,
    'items_without_usable_quantity': 513, 'items_with_missing_quantity': 511,
    'items_with_conflicting_or_shared_quantity': 2,
    'items_with_source_reported_quantity': 159, 'pricing_listed_unverified': 573,
    'pricing_reference_only': 182, 'records_with_review_issues': 216,
    'new_merges': 0, 'stock_verified': 0, 'quote_enabled': 0, 'import_approved': 0,
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def filehash(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def indexed(rows, key):
    result = {}
    for row in rows:
        value = row[key]
        require(isinstance(value, str) and bool(value.strip()) and value not in result,
                f'Empty or duplicate {key}: {value!r}')
        result[value] = row
    return result


def load_package(root):
    path = root / 'output/inventory_final_migration.json'
    report = json.loads((root / 'reports/final_migration_validation.json').read_bytes())
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    p = json.loads(raw)
    require(digest == report['package_sha256'], 'Package checksum differs from validation report')
    require(p['schema_version'] == 'inventory-handoff-1', 'Unsupported package version')
    require(p['status'] == report['status'] == 'technically_validated_handoff', 'Invalid package status')
    require(p['import_approved'] is False and report['import_approved'] is False, 'Unexpected approval state')
    require(p['summary'] == report['summary'] == EXPECTED_SUMMARY, 'Unexpected package summary')
    require(p['policy'] == report['policy'] and p['input_fingerprints'] == report['input_fingerprints'], 'Report/package metadata mismatch')
    require(p['storage_base'] == 'output/media_organized/assets', 'Unexpected media base')
    require(not p['seasons'] and not p['season_associations'], 'Season mapping needs explicit implementation')
    print('Package SHA-256:', digest)
    return p, report, digest


def safe_key(key):
    pp = PurePosixPath(key)
    require(not pp.is_absolute() and pp.as_posix() == key and '\\' not in key
            and all(x not in ('', '.', '..') for x in key.split('/')), f'Unsafe media key: {key}')
    return pp


def safe_file(base, key):
    path = base / safe_key(key)
    require(path.resolve() == path and path.is_file(), f'Missing file or unsafe media path: {key}')
    return path


def check_media(base, records):
    require(base.is_dir() and base.resolve() == base, f'Missing or symlinked media root: {base}')
    for i, row in enumerate(records, 1):
        path = safe_file(base, row['storage_key'])
        require(path.stat().st_size == row['size_bytes'] and filehash(path) == row['sha256'],
                f'Media content mismatch: {row["storage_key"]}')
        if i % 100 == 0 or i == len(records):
            print(f'Media verified: {i}/{len(records)}', flush=True)


def stage_media(root, p):
    records = p['storage_objects']
    require(MEDIA_ROOT.is_dir() and MEDIA_ROOT.resolve() == MEDIA_ROOT,
            f'Development media root missing or symlinked: {MEDIA_ROOT}')
    dest = MEDIA_ROOT / PREFIX
    if dest.exists() or dest.is_symlink():
        check_media(dest, records)
        print('Existing staged media verified; nothing overwritten.')
        return
    src = root / p['storage_base']
    require(src.is_dir() and src.resolve() == src, f'Original organized media missing or symlinked: {src}')
    temp = Path(tempfile.mkdtemp(prefix='.official-2026-', dir=MEDIA_ROOT))
    try:
        for row in records:
            origin = safe_file(src, row['storage_key'])
            target = temp / safe_key(row['storage_key'])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, target)
        check_media(temp, records)
        require(not dest.exists() and not dest.is_symlink(), 'Staging destination appeared; refusing to overwrite')
        temp.rename(dest)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    print('Staged media:', dest)
    print('Original media and existing development files were not overwritten.')


def subset(r, *keys):
    return {k: r[k] for k in keys}


def build_rows(p, report, digest):
    """Validate all relationships and produce explicit DB mappings without connecting."""
    s = p['summary']
    catalog = indexed(p['items'] + p['rental_configurations'], 'id')
    families = indexed(p['product_families'], 'id')
    cats = indexed(p['categories'], 'id')
    prices = indexed(p['pricing'], 'id')
    assets = indexed(p['storage_objects'], 'id')
    mappings = indexed(p['asset_mappings'], 'drive_id')
    associations = indexed(p['media_associations'], 'id')
    links = indexed(p['media_asset_links'], 'id')
    refs = indexed(p['provenance']['source_references'], 'reference_id')
    sources = indexed(p['provenance']['source_records'], 'source_id')
    allids = [i for group in (catalog, families, cats, prices, assets, associations, links) for i in group]
    require(len(allids) == len(set(allids)), 'Duplicate UUID across entities')
    for i in allids:
        require(str(uuid.UUID(i)) == i, 'Invalid canonical UUID')
    require(len(p['items']) == s['inventory_candidates'] and len(p['rental_configurations']) == s['rental_configurations'], 'Catalog count mismatch')
    require(all(r['record_kind'] == 'item' for r in p['items']) and all(r['record_kind'] == 'rental_configuration' for r in p['rental_configurations']), 'Wrong record kind')
    require(len(sources) == s['source_rows_preserved'] and len(refs) == s['source_reference_occurrences'], 'Source count mismatch')
    require(sum(len(r['raw_cells']) for r in sources.values()) == s['source_cells_preserved'], 'Source cell mismatch')
    require(sum(c['hyperlink'] is not None for r in sources.values() for c in r['raw_cells']) == s['source_hyperlinks_preserved'], 'Source hyperlink mismatch')
    require(all(r['source_id'] in sources for r in refs.values()), 'Dangling source reference')
    for group in (catalog, families, cats, prices):
        indexed(group.values(), 'source_key')
    batch = str(uuid.uuid5(uuid.NAMESPACE_URL, 'purchasing-assistant:inventory:' + digest))
    verified_time = datetime.now(timezone.utc)
    rows = {}
    rows['inventory_import_batches'] = [dict(id=batch, package_sha256=digest,
        schema_version=p['schema_version'], source_name=p['provenance']['source_metadata']['summary']['source_workbook'],
        summary=s, provenance={**p['provenance'], 'input_fingerprints':p['input_fingerprints'],
        'policy':p['policy'], 'package_created_at_utc':p['created_at_utc'], 'validation_report':report,
        'runtime_storage_prefix':PREFIX})]
    for f in families.values():
        require(set(f['member_ids']) == {r['id'] for r in catalog.values() if r['family_id'] == f['id']} and len(f['member_ids']) == len(set(f['member_ids'])), 'Family membership mismatch')
        require(all(x in sources for x in f['source_ids']), 'Missing family source')
    rows['product_families'] = [{**subset(f,'id','source_key','name','review_status','source_proposal'), 'import_batch_id':batch} for f in families.values()]
    sibling = set()
    for c in cats.values():
        seen = set(); chain = []; node = c
        while node:
            require(node['id'] not in seen, 'Category cycle')
            seen.add(node['id']); chain.append(node['name'])
            parent = node['parent_id']
            require(parent is None or parent in cats, 'Unknown category parent')
            node = cats[parent] if parent else None
        require(chain[::-1] == c['path'], 'Category path mismatch')
        key = (c['parent_id'],c['name'].strip().casefold())
        require(key not in sibling and bool(key[1]), 'Duplicate/blank sibling category'); sibling.add(key)
    rows['categories'] = [{**subset(c,'id','source_key','name','parent_id','source_labels','is_active'), 'import_batch_id':batch} for c in sorted(cats.values(),key=lambda r:len(r['path']))]
    membership = set(); root_names = defaultdict(set)
    rows['inventory_item_categories'] = []
    for m in p['category_associations']:
        item, cat = m['record_id'],m['category_id']
        require(item in catalog and cat in cats and (item,cat) not in membership, 'Invalid category membership')
        membership.add((item,cat)); root_names[item].add(cats[cat]['path'][0])
        rows['inventory_item_categories'].append(dict(inventory_item_id=item,category_id=cat))
    rows['inventory_items'] = []
    for r in catalog.values():
        q, qs = r['quantity'], r['quantity_status']
        require(qs in {'source_reported','unknown','conflict','possible_shared_stock'} and ((qs=='source_reported') == (q is not None)), 'Quantity/status mismatch')
        require(q is None or (type(q) is int and 0 <= q <= 2147483647), 'Invalid quantity')
        require(r['record_kind'] == 'item' or q is None, 'Configuration contains stock')
        require(r['physical_stock_verified'] is False and r['stock_count_eligible'] is False, 'Unexpected verified stock')
        require(r['family_id'] is None or r['family_id'] in families, 'Unknown family')
        require(all(x in sources for x in r['source_ids'] + r['supplemental_source_ids']), 'Unknown item source row')
        require(bool(root_names[r['id']]) and bool(r['name'].strip()), 'Missing category/name')
        vals = subset(r,'id','name','description','colors','size','record_kind','family_id','variant_label','dimensions','quantity','quantity_status','physical_stock_verified','stock_count_eligible','identity_status','identity_group_id','stock_overlap_review','is_active','review_issues','source_proposal')
        # Legacy category is a display/search summary, not the authoritative relationship.
        # Leave legacy price NULL: choosing a single price would misrepresent conditional prices.
        vals.update(source_inventory_id=r['source_key'], category='; '.join(sorted(root_names[r['id']])),
                    price=None, import_batch_id=batch)
        rows['inventory_items'].append(vals)
    def owner(r):
        kind, oid = r['owner_kind'],r['owner_id']
        if kind == 'family':
            require(oid in families, 'Unknown family owner')
            return dict(inventory_item_id=None, family_id=oid)
        require(oid in catalog and catalog[oid]['record_kind'] == kind, 'Unknown or wrong catalog owner')
        return dict(inventory_item_id=oid, family_id=None)
    rows['inventory_pricing'] = []
    for r in prices.values():
        require(r['quote_enabled'] is False and r['status'] in {'listed_unverified','reference_only'}, 'Price cannot be quoted')
        amount = None if r['amount'] is None else Decimal(r['amount'])
        require(amount is None or (amount.is_finite() and 0 <= amount <= Decimal('9999999999.99') and amount.as_tuple().exponent >= -2), 'Invalid price amount')
        rows['inventory_pricing'].append({**subset(r,'id','source_key','event_type','pricing_kind','pricing_unit','pricing_notes','delivery_travel_hours_min','status','review_flags','quote_enabled','source_proposal'), **owner(r), 'amount':amount,'price_type':r['type'],'import_batch_id':batch})
    indexed(assets.values(),'storage_key'); indexed(assets.values(),'sha256')
    rows['media_assets'] = []
    for r in assets.values():
        key = safe_key(r['storage_key'])
        require(re.fullmatch('[0-9a-f]{64}',r['sha256']) and key.stem == r['sha256'] and key.parent.name == r['sha256'][:2] and r['size_bytes'] > 0, 'Invalid asset metadata')
        rows['media_assets'].append({**subset(r,'id','sha256','size_bytes','mime_type','asset_type'), 'storage_key':PREFIX+'/'+r['storage_key'],'bytes_verified_at':verified_time,'import_batch_id':batch})
    rows['media_source_mappings'] = []; origins = defaultdict(set)
    for r in mappings.values():
        require(r['asset_id'] in assets, 'Unknown media asset'); a = assets[r['asset_id']]
        require(all(r[k] == a[k] for k in ('sha256','storage_key','asset_type','mime_type','size_bytes')) and r['content_validation']['passed'] is True, 'Asset mapping mismatch')
        origins[a['id']].add(r['drive_id'])
        rows['media_source_mappings'].append(dict(source_drive_id=r['drive_id'],asset_id=a['id'],original_filename=r['original_filename'],source_metadata=r,import_batch_id=batch))
    require(all(origins[r['id']] == set(r['source_drive_ids']) for r in assets.values()), 'Asset origins mismatch')
    rows['media_associations'] = []
    for r in associations.values():
        require(r['reference_id'] in refs, 'Unknown original media reference')
        rows['media_associations'].append({**subset(r,'id','reference_id','mapped_field','status','review_flags','source_proposal'), **owner(r), 'import_batch_id':batch})
    rows['media_asset_links'] = []; rows['inventory_photos'] = []
    order = Counter(); photo_pairs = set(); storage_pairs = set(); candidate_links = set(); association_counts = Counter()
    for r in links.values():
        require(r['association_id'] in associations and r['asset_id'] in assets and r['source_drive_id'] in mappings, 'Dangling media link')
        a = associations[r['association_id']]; asset = assets[r['asset_id']]
        require(a['owner_id'] == r['owner_id'] and a['owner_kind'] == r['owner_kind'] and mappings[r['source_drive_id']]['asset_id'] == r['asset_id'], 'Media owner or asset mismatch')
        pair = (a['id'],r['source_drive_id']); require(pair not in candidate_links, 'Duplicate candidate link'); candidate_links.add(pair); association_counts[a['id']] += 1
        display = r['status']=='display_provisional'
        require(r['status'] in {'display_provisional','review_only'} and r['association_verified'] is False, 'Unexpected verified media association')
        n = 0
        if display:
            require(r['owner_kind']=='item' and r['role']=='product_photo' and asset['asset_type']=='image' and a['status']=='direct_photo_proposal', 'Ineligible display photo')
            item = r['owner_id']; photo_pair = (item,r['source_drive_id']); storage_pair = (item,asset['id'])
            require(photo_pair not in photo_pairs and storage_pair not in storage_pairs, 'Duplicate display photo'); photo_pairs.add(photo_pair); storage_pairs.add(storage_pair)
            n = order[item]; order[item] += 1
            url = refs[a['reference_id']]['source_url']; require(bool(url), 'Missing original photo URL')
            rows['inventory_photos'].append(dict(id=str(uuid.uuid5(uuid.NAMESPACE_URL,'inventory-photo:'+r['id'])),inventory_item_id=item,drive_file_id=r['source_drive_id'],source_url=url,storage_path=PREFIX+'/'+asset['storage_key'],download_status='downloaded',display_order=n,asset_link_id=r['id']))
        rows['media_asset_links'].append({**subset(r,'id','association_id','asset_id','source_drive_id','original_filename','role','status','association_verified','source_proposal'),'display_order':n})
    require(all((association_counts[a['id']]==0) == (a['status']=='no_local_asset') for a in associations.values()), 'Media association coverage mismatch')
    expected = {'inventory_import_batches':1,'product_families':s['product_families'],'categories':s['categories'],'inventory_items':s['inventory_candidates']+s['rental_configurations'],'inventory_item_categories':s['category_associations'],'inventory_pricing':s['pricing_candidates'],'media_assets':s['unique_storage_objects'],'media_source_mappings':s['source_drive_assets'],'media_associations':s['media_associations'],'media_asset_links':s['proposed_asset_links'],'inventory_photos':s['provisional_display_photo_links']}
    require({k:len(v) for k,v in rows.items()} == expected,'Import row counts differ from package')
    require(sum(r['size_bytes'] for r in assets.values()) == s['organized_bytes'], 'Media byte count mismatch')
    require(sum(r['status']=='reference_only' for r in prices.values()) == s['pricing_reference_only'], 'Price status mismatch')
    require(sum(r['status']=='no_local_asset' for r in associations.values()) == s['media_associations_without_local_asset'], 'Missing media count mismatch')
    require(sum(bool(r['review_issues']) for r in catalog.values()) == s['records_with_review_issues'], 'Review count mismatch')
    require(sum(r['quantity'] is None for r in p['items']) == s['items_without_usable_quantity'], 'Unknown quantity count mismatch')
    return rows


def run_import(rows, p, apply):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'backend'))
    from app.database import get_connection
    from psycopg import sql
    from psycopg.types.json import Jsonb
    def table(name):
        return sql.Identifier(*name.split('.'))
    def scalar(cur, query, params=None):
        cur.execute(query, params); return cur.fetchone()[0]
    def count(cur,name):
        return scalar(cur,sql.SQL('SELECT count(*) FROM {}').format(table(name)))
    def counts(cur,names):
        return {name:count(cur,name) for name in names}
    def insert(cur,name,records):
        if not records: return
        cols = list(records[0]); require(all(set(r)==set(cols) for r in records), 'Inconsistent mapped columns')
        query = sql.SQL('INSERT INTO {} ({}) VALUES ({})').format(table('inventory.'+name),sql.SQL(', ').join(map(sql.Identifier,cols)),sql.SQL(', ').join(sql.Placeholder() for _ in cols))
        def adapt(v): return Jsonb(v) if isinstance(v,(dict,list)) else v
        cur.executemany(query,[tuple(adapt(r[c]) for c in cols) for r in records])
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            require(scalar(cur,'SELECT current_database()')==DEV_DB, 'Wrong database; no changes made')
            require(Path(os.environ['INVENTORY_PHOTO_DIR']).resolve()==MEDIA_ROOT, 'Backend media path is not the expected development path')
            cur.execute("SET LOCAL lock_timeout = '5s'")
            cur.execute("SET LOCAL statement_timeout = '120s'")
            cur.execute("SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname IN ('inventory','events','public')")
            live = {r[0] for r in cur.fetchall()}
            public = {'public.'+n for n in PUBLIC_TABLES}
            new = {'inventory.'+n for n in NEW_TABLES}
            managed = set(EXPECTED_OLD) | new | {'inventory.sync_history'}
            require(live == managed | public, f'Unexpected tables: missing {(managed|public)-live}; extra {live-(managed|public)}')
            cur.execute(sql.SQL('LOCK TABLE {} IN ACCESS EXCLUSIVE MODE').format(sql.SQL(', ').join(table(n) for n in sorted(managed))))
            cur.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.SQL(', ').join(table(n) for n in sorted(public))))
            old = counts(cur,EXPECTED_OLD); print('Existing development rows:',json.dumps(old,indent=2))
            require(old == EXPECTED_OLD, 'Test-data counts differ from approved snapshot; refusing to replace')
            require(all(n==0 for n in counts(cur,new).values()), 'New tables are not empty; refusing to overwrite a previous import or edits')
            require(scalar(cur,'SELECT count(*) FROM inventory.categories WHERE parent_id IS NOT NULL')==0, 'Existing category hierarchy; refusing replacement')
            require(scalar(cur,"SELECT count(*) FROM inventory.inventory_items WHERE import_batch_id IS NOT NULL OR record_kind <> 'item'")==0, 'Existing imported records/configurations')
            require(scalar(cur,'SELECT count(*) FROM inventory.inventory_photos WHERE asset_link_id IS NOT NULL')==0, 'Existing new photo links')
            # Reject any unexpected external FK into the reset area, regardless of delete behavior.
            cur.execute("""SELECT ns.nspname, c.relname, con.conname FROM pg_constraint con
              JOIN pg_class c ON c.oid=con.conrelid JOIN pg_namespace ns ON ns.oid=c.relnamespace
              JOIN pg_class target ON target.oid=con.confrelid JOIN pg_namespace tn ON tn.oid=target.relnamespace
              WHERE con.contype='f' AND tn.nspname IN ('inventory','events') AND ns.nspname NOT IN ('inventory','events')""")
            require(not cur.fetchall(), 'Unexpected external FK into inventory/events')
            preserved = counts(cur,sorted(public|{'inventory.sync_history'}))
            # Explicit dependency-safe deletes; no TRUNCATE CASCADE, no public writes.
            for name in EXPECTED_OLD:
                cur.execute(sql.SQL('DELETE FROM {}').format(table(name)))
                require(cur.rowcount==EXPECTED_OLD[name],f'Unexpected delete count for {name}')
                print('Removed test rows (transaction):',name,cur.rowcount)
            # Dictionary order is deliberately independent from FK insertion order.
            order = ['inventory_import_batches','product_families','categories','inventory_items','inventory_item_categories','inventory_pricing','media_assets','media_source_mappings','media_associations','media_asset_links','inventory_photos']
            for name in order:
                insert(cur,name,rows[name]); print('Inserted (transaction):',name,len(rows[name]))
            expected = {'inventory.'+k:len(v) for k,v in rows.items()}
            expected.update({k:0 for k in EXPECTED_OLD if k.startswith('events.')})
            expected.update({'inventory.seasons':0,'inventory.inventory_item_seasons':0,'inventory.inventory_audit_history':0})
            actual = counts(cur,expected); require(actual==expected, 'Post-import table count mismatch')
            cur.execute('SELECT record_kind,count(*) FROM inventory.inventory_items GROUP BY record_kind')
            require(dict(cur.fetchall()) == {'item':672,'rental_configuration':10},'Record kind mismatch')
            require(scalar(cur,"SELECT count(*) FROM inventory.inventory_items WHERE record_kind='item' AND quantity IS NULL")==513,'Unknown quantity mismatch')
            require(scalar(cur,'SELECT count(*) FROM inventory.inventory_items WHERE physical_stock_verified OR stock_count_eligible')==0,'Unexpected verified stock')
            require(scalar(cur,'SELECT count(*) FROM inventory.inventory_pricing WHERE quote_enabled')==0,'Unexpected quote-enabled pricing')
            require(scalar(cur,"SELECT count(*) FROM inventory.media_asset_links WHERE status='review_only'")==218,'Review-only media mismatch')
            require(scalar(cur,"SELECT count(*) FROM inventory.inventory_photos ph JOIN inventory.media_asset_links l ON l.id=ph.asset_link_id JOIN inventory.media_associations a ON a.id=l.association_id JOIN inventory.media_assets m ON m.id=l.asset_id WHERE l.status='display_provisional' AND l.role='product_photo' AND m.asset_type='image' AND ph.storage_path=m.storage_key AND a.inventory_item_id=ph.inventory_item_id AND ph.download_status='downloaded'")==423,'Photo compatibility mismatch')
            require(counts(cur,preserved)==preserved,'Preserved table counts changed')
            print('Post-import counts:',json.dumps(actual,indent=2))
            print('Public table counts and legacy sync history preserved.')
        if apply:
            conn.commit(); print('COMMIT: Official inventory imported into development database.')
        else:
            conn.rollback(); print('ROLLBACK: Dry run passed. No database changes persisted.')
    except BaseException:
        conn.rollback(); raise
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--migration-root',type=Path,default=MIGRATION_ROOT)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--check-package',action='store_true',help='Offline data mapping only')
    modes.add_argument('--stage-media',action='store_true',help='Copy and verify new media in the dev directory; no DB writes')
    modes.add_argument('--apply',action='store_true',help='Commit development replacement; default rolls back')
    args=parser.parse_args(); root=args.migration_root.expanduser().resolve()
    p,report,digest=load_package(root)
    rows=build_rows(p,report,digest)
    print('Mapped records:',json.dumps({k:len(v) for k,v in rows.items()},indent=2))
    if args.check_package:
        print('Package mapping passed; no media or database changes.'); return
    if args.stage_media:
        stage_media(root,p); return
    check_media(MEDIA_ROOT/PREFIX,p['storage_objects'])
    run_import(rows,p,args.apply)


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(f'IMPORT STOPPED: {exc}',file=sys.stderr)
        sys.exit(1)
