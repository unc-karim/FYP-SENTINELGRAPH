"""Check required imports and the preserved GPU runtime independently of Qwen."""

import importlib
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("module", [
    "requests", "pydantic", "yaml", "dotenv", "langgraph.graph", "agent_framework",
    "opentelemetry.trace", "opentelemetry.sdk.trace", "networkx", "torch",
])
def test_required_import(module):
    importlib.import_module(module)


@pytest.mark.station
def test_python_environment():
    assert sys.version_info[:2] == (3, 12)
    assert Path(sys.prefix).name == "fyp-ai"


@pytest.mark.gpu
def test_pytorch_cuda_inference():
    import torch
    assert torch.__version__ == "2.13.0+cu132"
    assert torch.cuda.is_available()
    assert torch.version.cuda == "13.2"
    matrix = torch.ones((32, 32), device="cuda")
    result = matrix @ matrix
    torch.cuda.synchronize()
    assert result.is_cuda
    assert result[0, 0].item() == 32
    convolution = torch.nn.Conv2d(1, 2, 3).cuda()
    output = convolution(torch.ones((1, 1, 8, 8), device="cuda"))
    torch.cuda.synchronize()
    assert output.shape == (1, 2, 6, 6)
    assert torch.backends.cudnn.is_available()
