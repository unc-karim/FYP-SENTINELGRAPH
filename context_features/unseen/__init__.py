"""Unseen-phrasing generalisation test of the scripted-cohort R-GCN models (graph only and frozen embedding).

``reproduce``  re-runs the original scripted training recipe on the original rows only and keeps the selected
               weights (the original runs kept predictions, not weights), checked against the archived predictions.
``wording``    the held-out message wording: new templates for every message of Karim's scripted cohort.
``cohort``     a new evaluation cohort: every group is executed twice from the same random context, once in Karim's
               wording ("familiar") and once in the held-out wording ("unseen"), plus look-alike negatives.
``overlap``    exact-, near-duplicate and lexical-overlap checks of the held-out wording against the original texts.
``evaluate``   frozen-weight inference on the new cohort, group bootstrap, familiar versus unseen comparison.
"""
