import dagster as dg

from orchestration.assets import greeting

defs = dg.Definitions(assets=[greeting])
