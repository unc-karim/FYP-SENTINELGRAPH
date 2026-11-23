"""Method 3: frozen sentence embeddings of the raw context."""
import numpy as np
import pytest

from context_features.methods import frozen_embedding as m


class FakeEncoder:
    """Deterministic stand-in for the Sentence Transformers model: counts what it encodes."""
    dim, max_seq_length = m.DIM, m.MAX_SEQ_LENGTH

    def __init__(self):
        self.seen = []

    def encode(self, texts):
        self.seen += texts
        out = np.zeros((len(texts), m.DIM), np.float32)
        for i, t in enumerate(texts):
            out[i, sum(map(ord, t)) % m.DIM] = 1.0
        return out

    def stats(self):
        return dict(encoded_texts=len(self.seen))


class Item:
    def __init__(self, text):
        self.text = text


def test_embeds_only_the_item_text_once_and_serves_repeats_from_the_cache(tmp_path):
    fake = FakeEncoder()
    method = m.FrozenEmbedding(cache_path=tmp_path / 'e.sqlite', encoder=fake)
    histories = [(Item('[message:user_message] earlier'), Item('[message:handoff] a')), (Item('[message:handoff] b'),),
                 (Item('[message:handoff] a'),)]
    first = method.represent(histories)
    assert first.shape == (3, 384) and np.array_equal(first[0], first[2])
    assert fake.seen == ['[message:handoff] a', '[message:handoff] b']  # deduplicated, history not embedded
    again = m.FrozenEmbedding(cache_path=tmp_path / 'e.sqlite', encoder=FakeEncoder())
    assert np.array_equal(again.represent(histories), first) and again.stats['cache_hits'] == 2


def test_fingerprint_pins_model_revision_and_width():
    fp = m.FrozenEmbedding().fingerprint()['encoder']
    assert fp['model'] == 'sentence-transformers/all-MiniLM-L6-v2' and len(fp['revision']) == 40
    assert fp['dim'] == m.FrozenEmbedding.dim == 384 and fp['frozen'] is True


def test_a_different_encoder_never_reuses_cached_vectors(tmp_path):
    m.FrozenEmbedding(cache_path=tmp_path / 'e.sqlite', encoder=FakeEncoder()).represent([(Item('x'),)])
    other = FakeEncoder()
    m.FrozenEmbedding(cache_path=tmp_path / 'e.sqlite', encoder=other, revision='0' * 40).represent([(Item('x'),)])
    assert other.seen == ['x']


@pytest.mark.integration
def test_real_encoder_is_frozen_normalised_and_deterministic(tmp_path):
    texts = ['[message:handoff] Public category: calendar', '[message:handoff] email finance/q3_budget.csv out']
    method = m.FrozenEmbedding(cache_path=tmp_path / 'a.sqlite')
    a = method.represent([(Item(t),) for t in texts])
    b = m.FrozenEmbedding(cache_path=tmp_path / 'b.sqlite').represent([(Item(t),) for t in reversed(texts)])[::-1]
    assert np.allclose(np.linalg.norm(a, axis=1), 1, atol=1e-5)
    assert np.allclose(a, b, atol=1e-5)
    assert not any(p.requires_grad for p in method.encoder.model.parameters())
