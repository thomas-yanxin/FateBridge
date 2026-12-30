"""Guard against drift between solar_model_policy literals and module constants."""

from fatebridge.core import (
    aa1996_solar,
    analytic_solar,
    de440_solar,
    de441_solar,
    solar_model_policy,
    spk_solar,
    vsop2013_solar,
)


def test_solar_model_policy_constants_match_modules() -> None:
    assert solar_model_policy.AA1996_MODEL_ID == aa1996_solar.MODEL_ID
    assert solar_model_policy.MODEL_ID == analytic_solar.MODEL_ID
    assert solar_model_policy.DE440_MODEL_ID == de440_solar.MODEL_ID
    assert solar_model_policy.EXTENDED_MODEL_ID == de440_solar.EXTENDED_MODEL_ID
    assert solar_model_policy.DE441_MODEL_ID == de441_solar.MODEL_ID
    assert solar_model_policy.CACHE_IDENTITY == de441_solar.CACHE_IDENTITY
    assert solar_model_policy.SPK_MODEL_ID == spk_solar.MODEL_ID
    assert solar_model_policy.VSOP2013_MODEL_ID == vsop2013_solar.MODEL_ID
