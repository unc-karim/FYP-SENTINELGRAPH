"""Check that the diagram preserves the API graph and exports safe, valid SVG.

Run from any directory with Python 3 and Node.js installed.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

FRONTEND = Path(__file__).resolve().parent
sys.path.insert(0, str(FRONTEND))
from pipeline_sources import read_source, sources


def render(graphs):
    script = """const fs = require('node:fs');
const {historyGraphSVG} = require('./dist/history_graph.js');
process.stdout.write(JSON.stringify(JSON.parse(fs.readFileSync(0, 'utf8')).map(historyGraphSVG)));"""
    result = subprocess.run(['node', '-e', script], cwd=FRONTEND,
                            input=json.dumps(graphs), capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


@unittest.skipUnless(shutil.which('node'), 'Node.js is required to run the viewer renderer')
class HistoryGraphTests(unittest.TestCase):
    def test_every_catalog_graph_preserves_nodes_edges_and_valid_svg(self):
        cases = [(name, read_source(item, cutoff)['graph'])
                 for name, item in sources().items() for cutoff in (0, 1, None)]
        for (name, graph), diagram in zip(cases, render([g for _, g in cases]), strict=True):
            with self.subTest(source=name, nodes=len(graph['nodes'])):
                root = ET.fromstring(diagram['svg'])
                nodes = [e.attrib['data-history-node'] for e in root.iter() if 'data-history-node' in e.attrib]
                edges = [e.attrib['data-history-edge'] for e in root.iter() if 'data-history-edge' in e.attrib]
                self.assertCountEqual(nodes, [n['id'] for n in graph['nodes']])
                self.assertCountEqual(edges, [e['id'] for e in graph['edges']])
                self.assertNotIn('NaN', diagram['svg'])
                self.assertEqual(root.tag, '{http://www.w3.org/2000/svg}svg')

    def test_untrusted_labels_are_text_and_isolated_nodes_survive(self):
        label = '<script>alert("log text")</script> & \'quoted\''
        graph = {'nodes': [dict(id=label, label=label, type='Entity', attrs={})], 'edges': []}
        diagram = render([graph])[0]
        root = ET.fromstring(diagram['svg'])
        self.assertEqual(len(root.findall('.//{http://www.w3.org/2000/svg}script')), 0)
        self.assertIn(label, ''.join(root.itertext()))
        nodes = [e for e in root.iter() if 'data-history-node' in e.attrib]
        self.assertEqual(nodes[0].attrib['data-history-node'], label)


if __name__ == '__main__':
    unittest.main(verbosity=2)
