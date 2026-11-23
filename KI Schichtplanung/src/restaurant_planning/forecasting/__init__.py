"""Nachfrageprognose; StaffDemandForecaster bleibt nur Zukunftsvertrag ohne Bedarfslabels."""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class FeatureValue:
    name: str
    value: float
    available_at: datetime


def validate_features(features: list[FeatureValue], prediction_at: datetime):
    """Auch Verzögerungsmerkmale müssen zum Prognosezeitpunkt verfügbar sein."""
    for feature in features:
        if feature.available_at > prediction_at:
            raise ValueError(f'Datenleck: {feature.name} war bei Prognose nicht bekannt')
        if feature.name in {'orders_current_window', 'actual_orders_target', 'historical_staffing_target'}:
            raise ValueError(f'Unzulässiges Eingabemerkmal: {feature.name}')


class StaffDemandForecaster(Protocol):
    def predict(self, features: list[FeatureValue], prediction_at: datetime) -> float: ...
