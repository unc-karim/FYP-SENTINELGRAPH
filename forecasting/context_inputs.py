"""Youssef's per-row context features as an extra readout block for the dynamic-graph R-GCN.

Two blocks, both keyed exactly like the static rows (run_id, decision_step, resource_id) and computed by Youssef's
builders from the audit-graph prefix of each step (``docs/models/context/README.md``):

- ``b1``  B1 resource binding (``sg-binding-features/0.1``, 5 columns): does a pending instruction name the target,
          one of its potential copies, or another resource. Permitted evidence only (message text, matched and never
          stored).
- ``b2r`` B2R content lineage, precision-aware measure ``approx`` (``sg-content-lineage/0.1``, 5 columns): has the
          target's content been copied, and does a pending instruction name a copy. Reads restricted tool-result
          payloads; Youssef marks it UNDER DEVELOPMENT and payload access still needs team approval, so it is only
          used in a separately labelled ablation variant.

This module only reads the parquet tables his CLIs write; it never imports ``context_features`` (his code stays his,
and ``forecasting`` keeps no dependency on it). Build the tables, on Colab, with:

    SG_CONTEXT_DATA=.runtime/forecasting python -m context_features.binding build --cohort native --karim .
    SG_CONTEXT_DATA=.runtime/forecasting python -m context_features.lineage.features build --cohort native \
        --measure approx --karim .

Every load checks the table's schema and that it was built from the same samples export (manifest sha256), joins on
the keys over ``frame[eligible]`` in the order ``rgcn.train`` iterates, and refuses any missing row.

    python -m forecasting.context_inputs check --cohort native     # firing rate per column, before any training
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from common.config.settings import ROOT

KEYS = ['run_id', 'decision_step', 'resource_id']
# Same layout as Youssef's ``context_features.store.cohort_paths``: <data>/context/<cohort>/<table dir>/
DATA = Path(os.environ.get('SG_CONTEXT_DATA') or ROOT / '.runtime/forecasting')
SAMPLES = {'native': 'native-samples', 'scripted': 'samples'}
BLOCKS = {
    'b1': dict(dir='binding', table='binding.parquet', header='binding_header.json', schema='sg-binding-features/0.1',
               columns=('bind__pending_names_target', 'bind__pending_names_potential_copy',
                        'bind__pending_names_other_resource', 'bind__has_pending', 'bind__steps_since_pending')),
    'b2r': dict(dir='lineage-approx', table='lineage.parquet', header='lineage_header.json',
                schema='sg-content-lineage/0.1', measure='approx',
                columns=('cont__pending_names_copy_overlap', 'cont__copy_overlap_max', 'cont__copies',
                         'cont__source_observed', 'cont__pending_names_copy_signed')),
}


class ContextTableError(RuntimeError):
    pass


def manifest_digest(samples: Path) -> str:
    return hashlib.sha256((Path(samples) / 'manifest.json').read_bytes()).hexdigest()


def table_header(cohort: str, block: str, data: Path = DATA) -> dict:
    spec = BLOCKS[block]
    path = Path(data) / 'context' / cohort / spec['dir'] / spec['header']
    if not path.exists():
        raise ContextTableError(f'no {block} table for {cohort} at {path.parent}; build it with Youssef\'s CLI first')
    return json.loads(path.read_text())


def load_block(frame: pd.DataFrame, cohort: str, block: str, samples: Path, data: Path = DATA) -> np.ndarray:
    """Raw (unstandardized) columns of one block for ``frame[eligible]``, in the order ``rgcn.train`` iterates."""
    spec = BLOCKS[block]
    header = table_header(cohort, block, data)
    if header.get('schema') != spec['schema'] or list(header.get('columns', spec['columns'])) != list(spec['columns']) \
            or header.get('measure', spec.get('measure')) != spec.get('measure'):
        raise ContextTableError(f'{block} table of {cohort} has another schema or columns: {header.get("schema")}')
    if header.get('samples_manifest_sha256') != manifest_digest(samples):
        raise ContextTableError(f'{block} table of {cohort} was built from another samples export; rebuild it')
    table = pd.read_parquet(Path(data) / 'context' / cohort / spec['dir'] / spec['table'],
                            columns=KEYS + list(spec['columns']))
    rows = frame[frame.eligible].reset_index(drop=True)[KEYS]
    joined = rows.merge(table, on=KEYS, how='left', validate='one_to_one')
    if len(joined) != len(rows) or joined[list(spec['columns'])].isna().any().any():
        raise ContextTableError(f'{block} table of {cohort} does not cover every eligible row')
    return joined[list(spec['columns'])].to_numpy(np.float32)


def context_matrix(frame: pd.DataFrame, cohort: str, blocks, samples: Path, data: Path = DATA) -> np.ndarray:
    """The requested blocks side by side, standardized on train rows (like ``dynamic_rgcn.static_matrix``)."""
    x = np.concatenate([load_block(frame, cohort, b, samples, data) for b in blocks], 1)
    train = (frame[frame.eligible].reset_index(drop=True).partition == 'train').to_numpy()
    mean, std = x[train].mean(0), x[train].std(0)
    return np.nan_to_num((x - mean) / np.where(std > 0, std, 1)).astype(np.float32)


def provenance(cohort: str, blocks, data: Path = DATA) -> dict:
    """What each block's table was built with, recorded in every result summary."""
    out = {}
    for b in blocks:
        h = table_header(cohort, b, data)
        out[b] = {k: h.get(k) for k in ('schema', 'version', 'measure', 'evidence', 'rows', 'samples_manifest_sha256')}
    return out


def firing(frame: pd.DataFrame, cohort: str, block: str, samples: Path, data: Path = DATA) -> pd.DataFrame:
    """Share of eligible rows where each column is nonzero, per partition, and whether it varies on train."""
    x = load_block(frame, cohort, block, samples, data)
    rows = frame[frame.eligible].reset_index(drop=True)
    parts = rows.partition.to_numpy()
    out = []
    for i, col in enumerate(BLOCKS[block]['columns']):
        row = dict(block=block, column=col, varies_on_train=bool(np.ptp(x[parts == 'train', i]) > 0))
        for p in dict.fromkeys(parts):
            row[f'nonzero_{p}'] = float((x[parts == p, i] != 0).mean())
        out.append(row)
    return pd.DataFrame(out)


def fires(frame: pd.DataFrame, cohort: str, blocks, samples: Path, data: Path = DATA) -> bool:
    """True if at least one column of the blocks varies on train rows (otherwise the block cannot change a model)."""
    return any(firing(frame, cohort, b, samples, data).varies_on_train.any() for b in blocks)


def main():
    from forecasting import experiment
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('check',))
    parser.add_argument('--cohort', choices=tuple(SAMPLES), required=True)
    parser.add_argument('--blocks', nargs='+', choices=tuple(BLOCKS), default=list(BLOCKS))
    parser.add_argument('--data', type=Path, default=DATA)
    args = parser.parse_args()
    samples = args.data / SAMPLES[args.cohort]
    frame = experiment.load(samples, transfer=False)
    report = pd.concat([firing(frame, args.cohort, b, samples, args.data) for b in args.blocks], ignore_index=True)
    print(report.round(4).to_string(index=False))
    out = args.data / 'context' / args.cohort / 'firing.json'
    out.write_text(report.to_json(orient='records', indent=1))
    print('fires' if report.varies_on_train.any() else 'constant on train: context cannot change the model')


if __name__ == '__main__':
    main()
