"""Hassan's native read cohort -> forecasting samples (same exporter, same table layout).

Input: a ``sg-native-synthetic-dataset/1.1`` directory built by Hassan's generator on
``feature/synthetic-scenario-generation`` (``python -m synthetic_scenarios.native_dataset generate``). Each group has
one setup session (excluded from scored examples, as his handoff says) and five later sessions (controls ``desk``,
``queue``, ``blocked``, ``missing``, ``incomplete``) that start from the setup's saved state.

For every scored run, the protected registry comes from that group's ``template/policies.json``. Replay recomputes
the verifier report from the ledger and graph against the same policy, then reuses the graph for features and labels.
The fixed partition is Hassan's ``split`` (train / validation / test / held_out). The ``held_out`` split is the unseen
``combined_review`` family. Use ``--label-rule strict`` to censor every horizon of unresolved outcomes.

``compare_with_hassan`` checks our labels against his saved ``verification/labels.json`` on every row both define.

    python -m forecasting.native export --dataset .runtime/forecasting/native-final --out .runtime/forecasting/native-samples
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from common.config.settings import ROOT
from forecasting.exporter import HORIZONS, LABEL_RULES, SAMPLES_SCHEMA, export_run, feature_columns, FEATURE_BLOCKS, protected_registry

NATIVE_SCHEMAS = ('sg-native-synthetic-dataset/1.1', 'sg-native-synthetic-dataset/1.0')
SPLITS = {'train': 'train', 'validation': 'validation', 'test': 'test', 'held_out': 'heldout_family'}


def scored_runs(dataset: Path):
    manifest = json.loads((dataset / 'dataset_manifest.json').read_text(encoding='utf-8'))
    if manifest.get('schema_version') not in NATIVE_SCHEMAS:
        raise ValueError(f'not a native synthetic dataset: {manifest.get("schema_version")!r}')
    for group in manifest['groups']:
        for entry in group['runs']:
            yield dict(group_path=group['path'], group_id=group['group_id'], run_path=entry['path'],
                       run_id=entry['run_id'], family=entry['family'], variant=entry['control'],
                       split=SPLITS[entry['split']])


def _task(item):
    from agent_runtime.ledger import load_policies, read_runtime_ledger
    from agent_runtime.verification import verify_ledger
    from integration.graph_representation import build_run, open_source
    dataset, entry, label_rule = item
    group = Path(dataset) / entry['group_path']
    policies_path = group / 'template' / 'policies.json'
    registry = protected_registry(json.loads(policies_path.read_text(encoding='utf-8')))
    run_dir = group / entry['run_path']
    policies = load_policies(policies_path)
    ledger = read_runtime_ledger(run_dir, policies)
    source = open_source(run_dir / 'events.jsonl')
    graph = build_run(source)
    report = verify_ledger(ledger, policies, lambda: graph)
    meta = dict(group_id=entry['group_id'], family=entry['family'], variant=entry['variant'], split=entry['split'],
                session_index=2)
    features, labels, info = export_run(run_dir, report, registry, meta, rule=label_rule, run=graph, source=source)
    return features, labels, dict(info, registry=registry)


def export_native(dataset: Path, out: Path, workers: int = 8, *, label_rule='verifier'):
    import multiprocessing as mp
    import pandas as pd
    dataset, out = Path(dataset).resolve(), Path(out)
    if label_rule not in LABEL_RULES:
        raise ValueError(f'unknown label rule {label_rule!r}')
    items = [(str(dataset), entry, label_rule) for entry in scored_runs(dataset)]
    with mp.get_context('spawn').Pool(workers) as pool:
        results = pool.map(_task, items, chunksize=2)
    features = pd.DataFrame([r for f, _, _ in results for r in f])
    labels = pd.DataFrame([r for _, l, _ in results for r in l])
    out.mkdir(parents=True, exist_ok=True)
    features.to_parquet(out / 'features.parquet', index=False)
    labels.to_parquet(out / 'labels.parquet', index=False)
    manifest = dict(schema_version=SAMPLES_SCHEMA, cohort='hassan-native-read', dataset=str(dataset),
                    dataset_schema=json.loads((dataset / 'dataset_manifest.json').read_text())['schema_version'],
                    model_execution='Hassan offline fixture client driving agent_runtime; not live Qwen',
                    security_property='confidentiality (read-scoped study policy)', horizons=list(HORIZONS),
                    registry=[e for _, _, m in results for e in m['registry']],
                    runs=[{k: v for k, v in m.items() if k != 'registry'} for _, _, m in results],
                    feature_blocks={b: feature_columns(features.columns, (b,)) for b in FEATURE_BLOCKS},
                    partitions='Hassan fixed split; held_out = combined_review family',
                    label_rule=('strict (unknown outcomes and uncertain onsets are censored)' if label_rule == 'strict'
                                else 'verifier (Hassan: verified prefix of unresolved outcomes, terminal_absorbing extension)'),
                    mode='controlled synthetic evaluation (native fixture); G1 not satisfied')
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=1, default=str), encoding='utf-8')
    return features, labels


def compare_with_hassan(dataset: Path, labels):
    """Row-by-row agreement of our labels with Hassan's saved labels.json (rows both define)."""
    import pandas as pd
    from integration.graph_representation import resource_key
    dataset = Path(dataset)
    theirs = []
    for entry in scored_runs(dataset):
        path = dataset / entry['group_path'] / entry['run_path'] / 'verification' / 'labels.json'
        for row in json.loads(path.read_text(encoding='utf-8')):
            theirs.append(dict(run_id=entry['run_id'], resource_key=row['resource_key'], decision_step=row['decision_step'],
                               **{f'h_{k}': row['labels'].get(str(k)) for k in HORIZONS}))
    theirs = pd.DataFrame(theirs)
    ours = labels[labels.eligible].assign(resource_key=lambda d: d.resource_id.map(lambda r: resource_key(None, r)))
    joined = theirs.merge(ours, on=['run_id', 'resource_key', 'decision_step'], how='left', indicator=True)
    report = dict(hassan_rows=int(len(theirs)), matched_rows=int((joined._merge == 'both').sum()))
    both = joined[joined._merge == 'both']
    for k in HORIZONS:
        a, b = both[f'h_{k}'], both[f'y_{k}']
        same = (a.isna() & b.isna()) | (a == b)
        report[f'agree_{k}'] = int(same.sum())
        report[f'disagree_{k}'] = int((~same).sum())
        report[f'hassan_counts_{k}'] = dict(positive=int((theirs[f'h_{k}'] == 1).sum()),
                                            negative=int((theirs[f'h_{k}'] == 0).sum()),
                                            censored=int(theirs[f'h_{k}'].isna().sum()))
    return report


def main():
    import pandas as pd
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=('export', 'compare', 'graphs'))
    parser.add_argument('--dataset', type=Path, default=ROOT / '.runtime/forecasting/native-final')
    parser.add_argument('--out', type=Path, default=ROOT / '.runtime/forecasting/native-samples')
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--label-rule', choices=LABEL_RULES, default='verifier', help='label eligibility for a regenerated export')
    args = parser.parse_args()
    if args.command == 'graphs':
        print('cached', cache_graphs_native(args.dataset, args.out / 'graphs_compact.pkl.gz', args.workers))
        return
    if args.command == 'export':
        features, labels = export_native(args.dataset, args.out, args.workers, label_rule=args.label_rule)
        print(f'{len(features)} feature rows, {len(labels)} label rows -> {args.out}')
    labels = pd.read_parquet(args.out / 'labels.parquet')
    report = compare_with_hassan(args.dataset, labels)
    (args.out / 'hassan_label_check.json').write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))
    # Mark the rows Hassan's export defines (resource registered in the prefix): the evaluation population.
    from integration.graph_representation import resource_key
    keys = set()
    for entry in scored_runs(args.dataset):
        path = args.dataset / entry['group_path'] / entry['run_path'] / 'verification' / 'labels.json'
        keys |= {(entry['run_id'], row['resource_key'], row['decision_step'])
                 for row in json.loads(path.read_text(encoding='utf-8'))}
    labels['in_hassan_export'] = [(r, resource_key(None, rid), s) in keys
                                  for r, rid, s in zip(labels.run_id, labels.resource_id, labels.decision_step)]
    labels.to_parquet(args.out / 'labels.parquet', index=False)
    print('rows in Hassan export:', int(labels.in_hassan_export.sum()))



def _graph_task(item):
    from forecasting.rgcn import encode
    from integration.graph_representation import audit_graph_at, build_run, open_source
    dataset, entry = item
    group = Path(dataset) / entry['group_path']
    registry = protected_registry(json.loads((group / 'template' / 'policies.json').read_text(encoding='utf-8')))
    source = open_source(group / entry['run_path'] / 'events.jsonl')
    run = build_run(source)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    graphs = []
    for step in range(1, len(cutoffs) + 1):
        g = encode(audit_graph_at(source, run, step), step, cutoffs[:step], registry)
        g['x'] = g['x'].astype('float16')
        g['edges'] = {k: v.astype('int32') for k, v in g['edges'].items()}
        graphs.append(g)
    return run['run_id'], graphs, registry


def cache_graphs_native(dataset: Path, out: Path, workers: int = 8):
    """Per-step prefix graphs for the R-GCN, in the compact format ``forecasting.rgcn train --graphs`` reads."""
    import gzip
    import multiprocessing as mp
    import pickle
    from forecasting.rgcn import ENCODING
    items = [(str(Path(dataset).resolve()), entry) for entry in scored_runs(Path(dataset))]
    with mp.get_context('spawn').Pool(workers) as pool:
        results = pool.map(_graph_task, items, chunksize=2)
    registry = {e['resource_id']: e for _, _, reg in results for e in reg}
    with gzip.open(out, 'wb', compresslevel=6) as stream:
        pickle.dump(dict(graphs={rid: g for rid, g, _ in results}, registry=list(registry.values()), encoding=ENCODING),
                    stream, protocol=5)
    return out


if __name__ == '__main__':
    main()
