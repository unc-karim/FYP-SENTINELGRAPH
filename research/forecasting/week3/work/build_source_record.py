import json, hashlib
from pathlib import Path
out=Path('outputs/Week4_Research_Package')
items=[
('R01',2019,'Husak et al.','Survey of Attack Projection, Prediction, and Forecasting in Cyber Security','https://www.ics.muni.cz/en/research/publications/1434138','University abstract and metadata; linked full-text retrieval did not yield readable text.'),
('R02',2002,'Sheyner et al.','Automated Generation and Analysis of Attack Graphs','https://www.cs.columbia.edu/~wing/publications/Sheyner-Wing02.pdf','Author-hosted PDF record and searchable abstract/attack-graph definition excerpts; PDF text extraction was sparse.'),
('R03',2008,'Frigault et al.','Measuring Network Security Using Dynamic Bayesian Network','https://csrc.nist.gov/CSRC/media/Projects/Measuring-Security-Risk-in-Enterprise-Networks/documents/qop2008_DBN_paper.pdf','Full text accessible; abstract, problem statement, and temporal-security formulation inspected.'),
('R04',2017,'Bilge, Han, Dell\'Amico','RiskTeller: Predicting the Risk of Cyber Incidents','https://users.umiacs.umd.edu/~tudor/courses/ENEE657/Fall19/papers/Bilge17.pdf','Full text accessible; abstract, machine profiles, dataset, and historical-feature/future-label sections inspected.'),
('R05',1972,'Cox','Regression Models and Life-Tables','https://rss.onlinelibrary.wiley.com/doi/10.1111/j.2517-6161.1972.tb00899.x','Publisher summary and metadata inspected; full paper not read in this session.'),
('R06',1971,'Hawkes','Spectra of some self-exciting and mutually exciting point processes','https://academic.oup.com/biomet/article-abstract/58/1/83/224809','Publisher search result and abstract excerpt; direct retrieval failed. Secondary-priority candidate only.'),
('R07',2017,'Du et al.','DeepLog: Anomaly Detection and Diagnosis from System Logs through Deep Learning','https://nlp.cs.utah.edu/assets/pdfs/du2017deeplog.pdf','Full text accessible; original anomaly-detection objective and LSTM sequence formulation inspected.'),
('R08',2017,'Hamilton, Ying, Leskovec','Inductive Representation Learning on Large Graphs','https://proceedings.neurips.cc/paper/2017/hash/5dd9db5e033da9c6fb5ba83c7a7ebea9-Abstract.html','Official proceedings abstract and metadata inspected.'),
('R09',2017,'Schlichtkrull et al.','Modeling Relational Data with Graph Convolutional Networks','https://arxiv.org/abs/1703.06103','Original preprint abstract and metadata inspected; year is preprint year.'),
('R10',2020,'Hu, Dong, Wang, Sun','Heterogeneous Graph Transformer','https://arxiv.org/abs/2003.01332','Full text accessible; type-dependent representation, relative temporal encoding section, and ablation discussion inspected.'),
('R11',2020,'Xu et al.','Inductive Representation Learning on Temporal Graphs','https://arxiv.org/abs/2002.07962','Original abstract and PDF temporal-attention/time-encoding formulation inspected.'),
('R12',2020,'Rossi et al.','Temporal Graph Networks for Deep Learning on Dynamic Graphs','https://arxiv.org/abs/2006.10637','Full text accessible; graph event model, memory/encoder-decoder components, and training section inspected.'),
('R13',2023,'Huang et al.','Temporal Graph Benchmark for Machine Learning on Temporal Graphs','https://arxiv.org/abs/2307.01026','Abstract and full-text introduction/evaluation protocol inspected. Initial PDF open failed; retry through the paper link succeeded.'),
('R14',2006,'Davis and Goadrich','The Relationship Between Precision-Recall and ROC Curves','https://pages.cs.wisc.edu/~shavlik/abstracts/davis.icml06.abstract.html','Author publication abstract and original-paper searchable excerpts inspected.'),
('R15',2017,'Guo et al.','On Calibration of Modern Neural Networks','https://proceedings.mlr.press/v70/guo17a.html','Official proceedings abstract and calibration/temperature-scaling summary inspected.'),
('R16',2024,'Debenedetti et al.','AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents','https://arxiv.org/abs/2406.13352','Original paper abstract, benchmark counts, and state-based evaluation descriptions inspected; repository separately recorded.'),
('R17',2019,'Milajerdi et al.','HOLMES: Real-time APT Detection through Correlation of Suspicious Information Flows','https://arxiv.org/abs/1810.01594','Original abstract, author-hosted paper search excerpts, and official conference architecture slides inspected; preprint dates to 2018.'),
('R18',2026,'Tan et al.','From Prompt Injection to Persistent Control: Defending Agentic Harness Against Trojan Backdoors','https://arxiv.org/abs/2605.31042','Full preprint text accessible; mechanism, benchmark, last-chance annotations, and limitations inspected; repository separately recorded.'),
('R19',2026,'Zha and Wang','Autonomous LLM Agent Worms: Cross-Platform Propagation, Automated Discovery and Temporal Re-Entry Defense','https://arxiv.org/abs/2605.02812','Full preprint text accessible; persistent re-entry formulation, controlled testbed, and disclosure/artifact limitations inspected.'),
('R20',2026,'Santos-Grueiro','Temporary Authority, Permanent Effects: Commit-Time Authorization for LLM Agents','https://arxiv.org/abs/2607.10487','Full preprint text accessible; authority witnesses, binding/eligibility signals, controlled-invalidation design, and stress-test qualification inspected.'),
('A01',None,'AgentDojo authors','AgentDojo official repository','https://github.com/ethz-spylab/agentdojo','README and linked project documentation inspected read-only. Not cloned, installed, or executed.'),
('A02',None,'ClawTrojan authors','ClawTrojan official repository','https://github.com/RUC-NLPIR/ClawTrojan','README included-artifact descriptions, annotation support, and data/release notes inspected read-only. Not cloned, installed, or executed.'),
('D01',None,'DARPA','Transparent Computing Engagement 3 data release','https://github.com/darpa-i2o/Transparent-Computing/blob/master/README-E3.md','Official README provenance scope and data-quality qualifications inspected.'),
('D02',None,'scikit-learn maintainers','Probability calibration','https://scikit-learn.org/stable/modules/calibration.html','Official reliability/Brier documentation inspected. No dependency on the displayed library version.'),
('D03',None,'scikit-survival maintainers','Evaluating Survival Models','https://scikit-survival.readthedocs.io/en/stable/user_guide/evaluating-survival-models.html','Official time-dependent evaluation, censoring, and IPCW support/limitations inspected.'),
]
sources=[dict(id=i,year=y,authors=a,title=t,url=u,reading_depth=d,accessed='2026-10-16',source_type='paper' if i.startswith('R') else 'official_artifact_or_documentation') for i,y,a,t,u,d in items]
inputs=[
'/Users/karim/Downloads/Week3_Minutes-1.pdf',
'/Users/karim/Downloads/Group7_Meeting-Minutes_Week2-4.pdf',
'/Users/karim/Downloads/Group7-Minutes-Progress-Week1-3.pdf',
'/Users/karim/Downloads/Weekly-Report-Karim-Abdallah-week1-2.pdf',
'/Users/karim/Downloads/Karim-Abdallah-week-2-Progress-Report-2.pdf',
'/Users/karim/Downloads/Karim-Week3-progress-3.pdf',
'/Users/karim/.codex/attachments/94f712f4-9756-409e-970b-311c93696d89/Pasted text.txt',
]
record={'review_date':'2026-10-16','review_type':'Targeted primary-source review; not exhaustive; not all sources read cover to cover','sources':sources,'user_inputs':[{'name':Path(p).name,'original_path':p,'sha256':hashlib.sha256(Path(p).read_bytes()).hexdigest()} for p in inputs]}
(out/'sources.json').write_text(json.dumps(record,indent=2)+'\n')
report=(out/'Research_Report.md').read_text()
matrix=report.split('## Appendix A. Paper-level evidence matrix\n',1)[1].split('## Appendix B.',1)[0]
(out/'Literature_Matrix.md').write_text('# Literature evidence matrix\n\n'+matrix+'\nReference details and URLs are in Research_Report.md and sources.json.\n')
print(f'Source record: {len(sources)} external sources ({sum(s[0].startswith("R") for s in items)} research works), {len(inputs)} supplied inputs.')
