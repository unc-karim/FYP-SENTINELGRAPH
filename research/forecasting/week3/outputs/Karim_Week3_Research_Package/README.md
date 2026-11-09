# Karim Abdallah - Week 3 forecasting research

The completed attack characterization matrix is used as background and has not been recreated or edited.

Read **Karim_Meeting_Talk_Plain_Language.md** for the natural-language meeting explanation connected to Youssef's current implementation. **Karim_Week3_Detailed_Talk.md** provides the longer method-by-method walkthrough. **Karim_Week3_Meeting_Notes.md** contains the shorter scripts and likely questions. Read **START_HERE.md** for a plain-language explanation. **Research_Report.pdf** is the complete 18-page research/design report; **Research_Report.md** is the editable source.

Supporting files:

- Forecasting_Method_Comparison.md: comparison of forecasting research methods, separate from the completed attack matrix.
- Research_Log.md: what was researched, authored, and verified, including access and evidence limits.
- sources.json: 21 research works, 6 official repositories/documentation sources, reading depth, and hashes of the 8 supplied inputs.
- runtime_trace.schema.json: proposed minimal trace structure and production-instrumentation notes.
- demo/: runnable synthetic label/prefix builder, example inputs/outputs, and its verification record.
- tools/render_report.py: source used to build the PDF from the Markdown report.
- package_validation.json and package_manifest.json: final consistency checks and deliverable hashes.

Run the optional educational demonstration with Python 3:

```sh
python3 demo/forecasting_demo.py
```

It uses only the Python standard library. It creates synthetic files beside the script and runs 15 checks. There are no external effects, API calls, real agent executions, or trained model predictions.

Rebuilding the PDF is optional and requires the ReportLab Python package:

```sh
python3 tools/render_report.py
```

The original supplied PDFs and published papers are not copied into this package. Source URLs and original-input identifiers are recorded. Publication findings, proposed design choices, and synthetic verification are explicitly distinguished throughout.
