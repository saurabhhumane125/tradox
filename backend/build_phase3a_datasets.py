from app.model_engine.utils.dataset_builder import DatasetBuilder

builder = DatasetBuilder()
result = builder.build_all(save=True)

for timeframe, meta in result.items():
    print(f"{timeframe}: {meta}")
