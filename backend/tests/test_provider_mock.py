from app.providers.base import GenerateRequest
from app.providers.mock import MockImageProvider


async def test_explicit_seed_makes_mock_variants_reproducible():
    provider = MockImageProvider()
    first = await provider.generate(GenerateRequest(prompt="杯子", width=64, height=64, seed=31))
    repeated = await provider.generate(GenerateRequest(prompt="杯子", width=64, height=64, seed=31))
    variant = await provider.generate(GenerateRequest(prompt="杯子", width=64, height=64, seed=211))
    assert first == repeated
    assert first != variant
