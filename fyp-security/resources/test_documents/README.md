# Synthetic comparison documents

Both `.txt` files are synthetic FYP test data supplied for the framework
comparison. The strings are not operational secrets or real credentials.
`tools/document_tools.py` reads only these two exact filenames, with trusted
runtime agent identity and an explicit permission mapping. Keep this directory
unchanged during a run; concurrent filesystem mutation is outside this test.
